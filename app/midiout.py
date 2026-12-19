"""零依赖 MIDI 输出：直接调用 winmm.dll，把手指动作变成 MIDI 音符/CC。"""
import ctypes
import threading
import time
from ctypes import wintypes

_WINMM = ctypes.WinDLL("winmm")


class _MIDIOUTCAPSW(ctypes.Structure):
    _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD),
                ("vDriverVersion", wintypes.DWORD),
                ("szPname", ctypes.c_wchar * 32), ("wTechnology", wintypes.WORD),
                ("wVoices", wintypes.WORD), ("wNotes", wintypes.WORD),
                ("wChannelMask", wintypes.WORD), ("dwSupport", wintypes.DWORD)]


def list_ports():
    """返回可用的 MIDI 输出端口名称列表，索引即端口号。"""
    count = _WINMM.midiOutGetNumDevs()
    names = []
    for i in range(count):
        caps = _MIDIOUTCAPSW()
        _WINMM.midiOutGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps))
        names.append(caps.szPname)
    return names


def _short_msg(handle, status, data1=0, data2=0):
    message = status | (data1 << 8) | (data2 << 16)
    _WINMM.midiOutShortMsg(handle, message)


# 食指/中指/无名指/小指 -> 和弦内音（由根音+性质动态决定）
FINGER_NOTES = (60, 64, 67, 72)   # 仅作回退：C4 E4 G4 C5

# 调式音阶（跟随和弦性质）：大调 / 自然小调
MAJ_SCALE = (0, 2, 4, 5, 7, 9, 11)
MIN_SCALE = (0, 2, 3, 5, 7, 8, 10)
PHRYGIAN = (0, 1, 3, 5, 7, 8, 10)   # 弗里几亚：dark wave / 弗拉门戈的阴森色彩

# GM 鼓映射（通道 10）：Ableton Drum Rack 直接认
DRUM_NOTES = {'kick': 36, 'snare': 38, 'hat': 42, 'openhat': 46}
SCALE_DEGREES = 15  # 两个八度的音位数


def scale_note(root_midi, quality, degree, dark=False):
    """root 上方一个八度起，按调式音阶取第 degree 个音（0..14）。
    dark=True 时强制弗里几亚。"""
    if dark:
        scale = PHRYGIAN
    else:
        scale = MIN_SCALE if quality in ('min', 'min7') else MAJ_SCALE
    degree = max(0, min(SCALE_DEGREES - 1, degree))
    oct_, idx = divmod(degree, 7)
    return root_midi + 12 + oct_ * 12 + scale[idx]
NOTE_THRESHOLD = 10        # velocity 低于此值视为松开
VELO_DELTA = 8             # 速度变化超过此值才重触发
CC_EXPRESSION = 11
CC_PAN = 10

# C 大调音阶（半音偏移）：C D E F G A B（保留供其他地方用）
SCALE = (0, 2, 4, 5, 7, 9, 11)
NOTE_NAMES = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')

# 和弦性质 -> 四个音相对根音的半音偏移（1 3 5 7/8）
CHORD_TONES = {
    'minor': (0, 3, 7, 12),
    'min7':  (0, 3, 7, 10),
    'major': (0, 4, 7, 12),
    'maj7':  (0, 4, 7, 11),
    'dom7':  (0, 4, 7, 10),
}
QUALITY_LABEL = {
    'minor': 'm', 'min7': 'm7', 'major': '', 'maj7': 'maj7', 'dom7': '7',
}
QUALITY_ORDER = ('minor', 'min7', 'major', 'maj7', 'dom7')


def chord_quality(openness):
    """张开度 0..1 -> 和弦性质：握拳暗，张开亮。"""
    o = max(0.0, min(1.0, openness))
    if o < 0.20: return 'minor'
    if o < 0.40: return 'min7'
    if o < 0.60: return 'major'
    if o < 0.80: return 'maj7'
    return 'dom7'


def root_from_y(y, base_octave=48, octaves=2):
    """手腕 Y（0=画面顶,1=底）-> 根音 MIDI 号。
    半音阶，octaves 个八度。手抬高=高音，手放低=低音。"""
    y = max(0.0, min(1.0, y))
    semitones = octaves * 12
    idx = int((1.0 - y) * semitones)
    idx = max(0, min(semitones - 1, idx))
    return base_octave + idx


def chord_name(root_midi, quality):
    return NOTE_NAMES[root_midi % 12] + QUALITY_LABEL.get(quality, '')


class MidiEngine:
    def __init__(self):
        self.handle = None
        self.port_index = -1
        self.channel = 0
        self.notes = [None] * 4        # 每根手指当前的 (note, velocity)
        self._pending = [None] * 4   # 量化待触发的 (note, velocity, deadline)
        self.dark = False            # Dark Wave 模式：强制弗里几亚音阶
        self.last_expression = -1
        self.last_pan = -1
        self.current_root = 60
        self.current_quality = 'major'
        self._lock = threading.Lock()

    def open(self, port_index, channel=0):
        self.close()
        handle = ctypes.c_void_p()
        result = _WINMM.midiOutOpen(ctypes.byref(handle), port_index, 0, 0, 0)
        if result != 0:
            raise RuntimeError(f"无法打开 MIDI 端口 {port_index}（错误码 {result}）")
        self.handle = handle
        self.port_index = port_index
        self.channel = channel & 0x0F

    def close(self):
        if self.handle is None:
            return
        with self._lock:
            ch = self.channel
            _short_msg(self.handle, 0xB0 | ch, 123, 0)   # all notes off
        _WINMM.midiOutClose(self.handle)
        self.handle = None
        self.port_index = -1
        self.notes = [None] * 4
        self._pending = [None] * 4

    def _note_on(self, note, velocity):
        _short_msg(self.handle, 0x90 | self.channel, note, max(1, velocity))

    def _note_off(self, note):
        _short_msg(self.handle, 0x80 | self.channel, note, 0)

    def update(self, levels, openness, pan, root_midi=None, quality=None, next_grid=None, tips=None):
        """levels: 4 指弯曲量 0..1；openness: 张开度；pan: 0..1；
        root_midi/quality: 和弦之手。为 None 时回退到固定 FINGER_NOTES。
        next_grid: 下一个 16 分网格的 monotonic 时间，音符量化到该时刻触发。
        tips: 4 个指尖的 Y 坐标(0=顶部)。提供时每根手指在 2 个八度调式音阶里选音。"""
        if self.handle is None:
            return
        with self._lock:
            now = time.monotonic()
            # 触发到期的量化音符
            for i in range(4):
                pend = self._pending[i]
                if pend is not None and now >= pend[2]:
                    self._note_on(pend[0], pend[1])
                    self.notes[i] = (pend[0], pend[1])
                    self._pending[i] = None
            # 表情（整体响度）
            exp = max(0, min(127, int(openness * 127)))
            if exp != self.last_expression:
                _short_msg(self.handle, 0xB0 | self.channel, CC_EXPRESSION, exp)
                self.last_expression = exp

            # 声像
            panv = max(0, min(127, int(pan * 127)))
            if panv != self.last_pan:
                _short_msg(self.handle, 0xB0 | self.channel, CC_PAN, panv)
                self.last_pan = panv

            # 计算四根手指对应的音高
            if root_midi is not None and quality in CHORD_TONES:
                self.current_root = root_midi
                self.current_quality = quality
                finger_notes = tuple(root_midi + off for off in CHORD_TONES[quality])
            else:
                finger_notes = FINGER_NOTES

            for i in range(4):
                target = max(0, min(1, levels[i]))
                velocity = int(target * 127)
                if tips is not None:
                    y = max(0.0, min(1.0, tips[i]))
                    degree = int((1.0 - y) * (SCALE_DEGREES - 1) + 0.5)  # 顶部=高音
                    note = scale_note(getattr(self, 'current_root', 48), getattr(self, 'current_quality', 'maj'), degree, dark=self.dark)
                else:
                    note = finger_notes[i]
                current = self.notes[i]
                pend = self._pending[i]
                if velocity >= NOTE_THRESHOLD:
                    if current is None and pend is None:
                        # 量化：排到下一个 16 分网格
                        if next_grid is not None and next_grid > now:
                            self._pending[i] = (note, velocity, next_grid)
                        else:
                            self._note_on(note, velocity)
                            self.notes[i] = (note, velocity)
                    elif pend is not None:
                        # 已排队：更新音高/力度（和弦可能变了）
                        self._pending[i] = (note, velocity, pend[2])
                    elif current[0] != note or abs(velocity - current[1]) >= VELO_DELTA:
                        # 换和弦或力度大变：关旧音，新音排到网格上
                        self._note_off(current[0])
                        self.notes[i] = None
                        if next_grid is not None and next_grid > now:
                            self._pending[i] = (note, velocity, next_grid)
                        else:
                            self._note_on(note, velocity)
                            self.notes[i] = (note, velocity)
                else:
                    if pend is not None:
                        self._pending[i] = None
                    if current is not None:
                        self._note_off(current[0])
                        self.notes[i] = None

    def chord_display(self):
        return chord_name(self.current_root, self.current_quality)

    def drum(self, name, vel=1.0):
        """通道 10 发送鼓一击（Drum Rack / GM 兼容）。"""
        if self.handle is None:
            return
        note = DRUM_NOTES.get(name)
        if note is None:
            return
        v = max(1, min(127, int(vel * 127)))
        self._short_msg(0x90 | 9, note, v)
        self._short_msg(0x80 | 9, note, 0)

    def set_dark(self, on):
        self.dark = bool(on)

    def active_notes(self):
        return [t[0] for t in self.notes if t is not None]
