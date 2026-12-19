import time
from core import Motion, wire, endpoint_config

class Link:
    """Non-blocking protocol; accepts V1 but labels its remaining board ramp."""
    def __init__(self, motion, settings, log=lambda s:None):
        self.motion=motion; self.settings=settings; self.log=log
        self.serial=None; self.connected=False; self.fast=False; self.armed=False
        self.pending=''; self.action=''; self.message='连接 ESP32，然后张开手掌绑定'
        self.sent=0; self.acked=0; self.buffer=b''
        self.last_ack=0; self.opened=0; self.last_hello=0; self.pending_at=0
        self.last_log=0
    def send(self, line):
        if not self.serial: return
        data=(line+'\n').encode('ascii')
        if self.serial.write(data)!=len(data): raise OSError('串口写入不完整')
    def connect(self, port):
        import serial
        self.disconnect()
        s=serial.Serial(port=None,baudrate=115200,timeout=0,write_timeout=.1)
        s.dtr=False; s.rts=False; s.port=port; s.open()
        self.serial=s; self.opened=self.last_ack=time.monotonic(); self.last_hello=0
        self.buffer=b''; self.message='正在识别 ESP32…'; self.log('OPEN '+port)
    def disconnect(self):
        if self.serial:
            try: self.send('STOP')
            except Exception: pass
            self.serial.close()
        self.serial=None; self.connected=False; self.fast=False; self.armed=False
        self.pending=''; self.motion.stop()
    def stop(self):
        try: self.send('STOP')
        finally:
            self.motion.stop(); self.armed=False; self.pending=''
            self.message='已停止并释放输出'; self.log('STOP')
    def begin(self, action='follow'):
        if not self.connected: raise ValueError('请先连接 ESP32')
        if self.pending: return
        if action=='follow' and not self.motion.bound: raise ValueError('请先绑定手掌')
        if self.armed:
            if action=='follow': self.motion.start()
            else: self.motion.pause(); self.motion.targets=[0]*4
            return
        cfg=endpoint_config(self.settings['zero'],self.settings['fist'])
        self.motion.targets=[0]*4; self.action=action; self.pending='config'
        self.pending_at=self.last_ack=time.monotonic()
        self.send('CFG '+' '.join(map(str,cfg))); self.message='正在应用伸直零位…'
    def received(self, line, now):
        if line not in ('OK SET','PONG'): self.log('RX '+line)
        if line in ('HAND4 V1 25 26 27 14','HAND4 V2 FAST 25 26 27 14'):
            if self.armed or self.pending:
                self.motion.stop(); self.armed=False; self.pending=''
                self.message='ESP32 已重启，请重新开始'
            else: self.message='ESP32 已连接'
            self.fast='V2 FAST' in line; self.connected=True; self.last_ack=now
        if line=='PONG' or line.startswith('OK '): self.last_ack=now
        if line=='OK SET': self.acked+=1
        if line=='OK CFG' and self.pending=='config':
            self.pending='arm'; self.send('ARM')
        elif line=='OK ARM' and self.pending=='arm':
            self.pending=''; self.armed=True; self.sent=self.acked=0
            if self.action=='follow': self.motion.start()
            else: self.motion.pause()
        if line.startswith('ERR') or line=='STOP TIMEOUT':
            self.stop(); self.message='ESP32：'+line
    def tick(self, now):
        if not self.serial: return
        try:
            n=min(self.serial.in_waiting,8192)
            if n: self.buffer+=self.serial.read(n)
            if len(self.buffer)>8192: raise OSError('串口数据异常')
            while b'\n' in self.buffer:
                line,self.buffer=self.buffer.split(b'\n',1)
                self.received(line.decode('ascii',errors='replace').strip(),now)
            if not self.connected:
                if now-self.opened>12: raise OSError('未识别到配套固件；请检查连接或安装固件')
                if now-self.last_hello>1: self.send('HELLO'); self.last_hello=now
                return
            if self.pending and now-self.pending_at>2: raise OSError('配置超时')
            if now-self.last_ack>2: raise OSError('ESP32 无响应')
            target=self.motion.tick(now)
            if self.armed and target is not None:
                self.send(wire(target)); self.sent+=1
                if self.motion.following:
                    self.message='保持位置 · 手回来后自动继续' if self.motion.waiting else '连续跟随中'
                else: self.message='已暂停并保持位置'
                if now-self.last_log>1:
                    self.log(f'MOTION sent={self.sent} ack={self.acked} angles={target} hands={self.motion.count} waiting={self.motion.waiting}')
                    self.last_log=now
            elif not self.pending and now-self.last_hello>.5:
                self.send('PING'); self.last_hello=now
        except Exception as exc:
            self.disconnect(); self.message='连接已停止：'+str(exc); self.log(self.message)
