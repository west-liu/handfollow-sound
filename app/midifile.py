"""把手势录成标准 MIDI 文件（SMF format 0），可直接拖进 Ableton Live。"""
import os
import time


def _vlq(n):
    buf = [n & 0x7F]
    n >>= 7
    while n:
        buf.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(buf))


class Recorder:
    """按真实时间记录音符 / CC，导出时按 BPM 换算成 tick。"""

    def __init__(self):
        self.events = []      # (秒, status, d1, d2)
        self.active = {}
        self.t0 = 0.0
        self.running = False

    def start(self):
        self.events = []
        self.active = {}
        self.t0 = time.monotonic()
        self.running = True

    def _now(self):
        return time.monotonic() - self.t0

    def note_on(self, note, velocity):
        if not self.running:
            return
        note = max(0, min(127, int(note)))
        vel = max(1, min(127, int(velocity)))
        if note in self.active:
            self.events.append((self._now(), 0x80, note, 0))
        self.active[note] = self._now()
        self.events.append((self._now(), 0x90, note, vel))

    def note_off(self, note):
        if not self.running:
            return
        note = int(note)
        if note in self.active:
            self.events.append((self._now(), 0x80, note, 0))
            self.active.pop(note, None)

    def cc(self, num, value):
        if not self.running:
            return
        self.events.append((self._now(), 0xB0, int(num), max(0, min(127, int(value)))))

    def all_off(self):
        for n in list(self.active):
            self.note_off(n)

    def stop(self):
        self.all_off()
        self.running = False

    def save(self, path, bpm=112.0, ppq=480):
        self.all_off()
        return self.save_multi(path, [('HandFollow', self.events)], bpm=bpm, ppq=ppq)

    def save_multi(self, path, tracks, bpm=112.0, ppq=480):
        """tracks = [(轨道名, [(秒, status, d1, d2), ...]), ...]，写成 format 1 多轨。
        每轨用独立 MIDI 通道，MuseScore / Live 才会把它们分成不同的乐器轨。"""
        chunks = []
        for idx, (name, evs) in enumerate(tracks):
            ch = idx & 0x0F
            evs = sorted(evs, key=lambda e: e[0])
            track = bytearray()
            if name:
                nb = name.encode('utf-8')
                track += b'\x00\xff\x03' + _vlq(len(nb)) + nb
            us = int(round(60_000_000 / bpm))
            track += b'\x00\xff\x51\x03' + us.to_bytes(3, 'big')
            track += b'\x00' + bytes((0xC0 | ch, 0))   # Program Change：钢琴
            last = 0
            for t, st, d1, d2 in evs:
                tick = max(last, int(round(t * bpm / 60.0 * ppq)))
                track += _vlq(tick - last) + bytes(((st & 0xF0) | ch, d1 & 0x7F, d2 & 0x7F))
                last = tick
            track += b'\x00\xff\x2f\x00'
            chunks.append(b'MTrk' + len(track).to_bytes(4, 'big') + bytes(track))
        if not chunks:
            return None
        header = b'MThd' + (6).to_bytes(4, 'big') + (1).to_bytes(2, 'big') + len(chunks).to_bytes(2, 'big') + ppq.to_bytes(2, 'big')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(header + b''.join(chunks))
        total = sum(len(e) for _, e in tracks)
        end = max([e[-1][0] for _, e in tracks if e] or [0.0])
        return path, total, end
