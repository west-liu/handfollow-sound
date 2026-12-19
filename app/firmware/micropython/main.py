"""Four-finger ESP32 controller. UART0 115200. Maximum-speed targets; PWM disabled on boot.
Protocol compatible with the included Mac app; no network / thumb control.
"""
import math
from machine import Pin, PWM
import time
import sys
import select

PINS = (25, 26, 27, 14)

class Hand:
    def __init__(self):
        self.pwm = []
        self.zero = [500] * 4
        self.fist = [1500] * 4
        self.current = [0.0] * 4
        self.target = [0.0] * 4
        self.configured = False
        self.last_command = time.ticks_ms()
        self.stop()

    def stop(self):
        for pwm in self.pwm:
            pwm.deinit()
        self.pwm = []
        for p in PINS:
            Pin(p, Pin.OUT, value=0)

    def output(self, i):
        us = self.zero[i] + (self.fist[i] - self.zero[i]) * self.current[i] / 90
        self.pwm[i].duty_u16(round(us * 65535 / 20000))

    def command(self, line):
        fields = line.split()
        if fields == ['HELLO']:
            return 'HAND4 V2 FAST 25 26 27 14'
        if fields == ['STOP']:
            self.stop()
            return 'OK STOP'
        if fields == ['PING']:
            return 'PONG'  # Does not feed motion timeout.
        if len(fields) == 9 and fields[0] == 'CFG':
            if self.pwm:
                return 'ERR ACTIVE'
            try:
                a = [int(x) for x in fields[1:]]
            except ValueError:
                return 'ERR CONFIG'
            if any(x < 500 or x > 2500 for x in a):
                return 'ERR RANGE'
            if any(not 100 <= abs(a[i] - a[i+1]) <= 1200 for i in (0,2,4,6)):
                return 'ERR RANGE'
            self.zero, self.fist = a[::2], a[1::2]
            self.configured = True
            return 'OK CFG'
        if fields == ['ARM']:
            if not self.configured:
                return 'ERR CONFIG'
            self.stop()
            self.current, self.target = [0.0]*4, [0.0]*4
            try:
                for p in PINS:
                    self.pwm.append(PWM(Pin(p), freq=50, duty_u16=0))
                for i in range(4):
                    self.output(i)
            except Exception:
                self.stop()
                return 'ERR PWM'
            self.last_command = time.ticks_ms()
            return 'OK ARM'
        if len(fields) == 5 and fields[0] == 'SET':
            if not self.pwm:
                return 'ERR DISARMED'
            try:
                a = [float(x) for x in fields[1:]]
            except ValueError:
                return 'ERR ANGLE'
            if any(not math.isfinite(x) or not 0 <= x <= 90 for x in a):
                return 'ERR ANGLE'
            # Apply the latest valid target immediately. PWM stays at 50 Hz;
            # actual shaft speed is determined by the MG90S, load and supply.
            self.target = a
            self.current = a[:]
            for i in range(4):
                self.output(i)
            self.last_command = time.ticks_ms()
            return 'OK SET'
        return 'ERR COMMAND'

    def tick(self):
        now = time.ticks_ms()
        if self.pwm and time.ticks_diff(now, self.last_command) > 600:
            self.stop()
            return 'STOP TIMEOUT'


def run():
    hand = Hand()
    poll = select.poll()
    poll.register(sys.stdin, select.POLLIN)
    line = ''
    overflow = False
    print(hand.command('HELLO'))
    try:
        while True:
            for _ in range(256):
                if not poll.poll(0):
                    break
                char = sys.stdin.read(1)
                if char == '\n':
                    print('ERR LONG' if overflow else hand.command(line))
                    line, overflow = '', False
                elif char != '\r':
                    if len(line) < 159 and not overflow:
                        line += char
                    else:
                        overflow = True
            result = hand.tick()
            if result:
                print(result)
            time.sleep_ms(1)
    finally:
        hand.stop()

if __name__ == '__main__':
    run()
