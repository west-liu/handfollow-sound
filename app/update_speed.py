"""Upgrade only the MicroPython hand program, with backup and readback verification.
Leaves PWM off; never arms or moves the hand during the update.
Run with the supplied Python environment after closing the hand app.
"""
from pathlib import Path
import datetime
import hashlib
import sys
import time
import serial
from mpremote.transport_serial import SerialTransport

ROOT = Path(__file__).resolve().parent
BACKUPS = ROOT / 'backups'
OLD = b'HAND4 V1 25 26 27 14'
NEW = b'HAND4 V2 FAST 25 26 27 14'

def connect(port):
    s = serial.Serial(port=None, baudrate=115200, timeout=0.2, write_timeout=2, exclusive=True)
    s.dtr = False
    s.rts = False
    s.port = port
    s.open()
    return s

def identify(port, expected):
    with connect(port) as s:
        received = b''
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            s.write(b'STOP\nHELLO\n')
            received = (received + s.read(1024))[-8192:]
            if any(version in received for version in expected):
                return received
        raise RuntimeError('配套固件握手未确认：' + repr(received[-500:]))

def main(port):
    program = (ROOT / 'firmware/micropython/main.py').read_bytes()
    compile(program, 'main.py', 'exec')
    if NEW not in program:
        raise RuntimeError('本地文件不是最快响应版本')
    identify(port, [OLD, NEW])
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup = BACKUPS / ('before-speed-' + stamp + '.py')
    backup.parent.mkdir(exist_ok=True)
    transport = SerialTransport(port, timeout=2)
    try:
        transport.enter_raw_repl(timeout_overall=10)
        previous = transport.fs_readfile('main.py')
        backup.write_bytes(previous)
        if backup.read_bytes() != previous:
            raise RuntimeError('备份校验失败，尚未修改主程序')
        print('BACKUP ' + str(backup), flush=True)
        transport.fs_writefile('main.next.py', program)
        if transport.fs_readfile('main.next.py') != program:
            raise RuntimeError('写入校验失败，原主程序保留')
        transport.exec("compile(open('main.next.py').read(), 'main.next.py', 'exec')")
        transport.exec("import os; os.rename('main.next.py', 'main.py'); os.sync()")
        if transport.fs_readfile('main.py') != program:
            raise RuntimeError('主程序回读不一致')
        print('VERIFIED sha256=' + hashlib.sha256(program).hexdigest(), flush=True)
        transport.exec_raw_no_follow('import machine; machine.reset()')
    finally:
        transport.close()
    time.sleep(1)
    identify(port, [NEW])
    print('PASS: HAND4 V2 FAST handshake; output stopped; no motion sent', flush=True)

if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('用法：python update_speed.py /dev/cu.usbserial-10')
    port = sys.argv[1]
    if port == '--auto':
        import serial.tools.list_ports
        ports = [p.device for p in serial.tools.list_ports.comports()
                 if p.device.startswith('/dev/cu.usb') and p.vid is not None]
        if len(ports) != 1:
            raise SystemExit('请只连接需要更新的ESP32，再重新打开更新程序。检测到：' + repr(ports))
        port = ports[0]
    main(port)
