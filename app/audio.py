"""Multi-scene generative music driven by hand landmarks.

Every scene is a small additive synth: harmonic stacks, optional detuned second
oscillator, its own chords and arpeggio tempo. Four scenes rotate automatically
so the background never repeats for long, and the hand modulates brightness,
register and melody. Audio is rendered in stereo with a short multi-tap delay.

Some scenes use real Ableton Live samples (Grand Piano, Ikembe, Synth pads,
Mallet Guitar) loaded directly from the Live Core Library.
"""
import glob
import math
import os
import shutil
import subprocess
import threading
import time
import wave

import numpy as np

SAMPLE_RATE = 48000
BLOCK = 512
ATTACK = 0.022
RELEASE = 0.090
MEL_W = 0.090
SAMPLE_ATK = int(SAMPLE_RATE * 0.008)  # 采样音起音 8ms 缓升，避免起音咔哒/爆音
CHORD_SECONDS = 7.0
SCENE_SECONDS = 75.0
TOOLS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools')
MUSIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'music')
# PLAY TRACK 只读取这一个目录里的曲子
TRACK_DIR = r'D:\events\20261107-COS-AI-TechArt-Night\audio\classic'
DELAY_SIZE = SAMPLE_RATE          # 1 s 环形缓冲
DELAY_TAPS = ((0.082, 0.22), (0.171, 0.13), (0.291, 0.07))

NOTES = (261.63, 329.63, 392.00, 523.25)      # 食指 C4 / 中指 E4 / 无名指 G4 / 小拇指 C5
NAMES = ('C4', 'E4', 'G4', 'C5')

MAJOR = (('C 大调九', (261.63, 329.63, 392.00, 493.88)),
         ('A 小七', (220.00, 261.63, 329.63, 392.00)),
         ('F 大七', (174.61, 220.00, 261.63, 329.63)),
         ('G 五', (196.00, 293.66, 392.00, 523.25)))
MINOR = (('A 小调', (220.00, 261.63, 329.63, 440.00)),
         ('D 小七', (146.83, 220.00, 261.63, 293.66)),
         ('F 大七', (174.61, 220.00, 261.63, 329.63)),
         ('E 小调', (164.81, 207.65, 246.94, 329.63)))
PENTA = (('C 五声', (261.63, 329.63, 392.00, 523.25)),
         ('A 五声', (220.00, 277.18, 329.63, 440.00)),
         ('F 五声', (174.61, 220.00, 261.63, 349.23)),
         ('G 五声', (196.00, 246.94, 293.66, 392.00)))
DARK = (('E 暗潮', (164.81, 246.94, 329.63, 392.00)),
        ('F 弗里几亚', (174.61, 220.00, 261.63, 329.63)),
        ('D 暗涌', (146.83, 174.61, 220.00, 293.66)),
        ('C 阴影', (130.81, 164.81, 196.00, 261.63)))
SYNTH = (('C 电子', (261.63, 392.00, 523.25, 659.25)),
         ('E 电子', (329.63, 493.88, 659.25, 830.61)),
         ('A 电子', (220.00, 329.63, 440.00, 554.37)),
         ('F 电子', (174.61, 261.63, 349.23, 440.00)))

POWER = (('E 五度', (82.41, 123.47, 164.81, 196.00)),
         ('G 五度', (98.00, 146.83, 196.00, 246.94)),
         ('A 五度', (110.00, 164.81, 220.00, 293.66)),
         ('D 五度', (73.42, 110.00, 146.83, 220.00)))

# EMOTION 模式下不同手势 = 不同音乐性格
# pad 音垫强度 / bass 低音强度 / bell 钟声周期与衰减 / stab 节奏和弦 / arp 分解和弦
EMO_GENRE = {
    0: dict(chs=None, pad=1.00, bass=0.050, bell=3.60, decay=0.85, stab=0.0, stab_iv=0.0, arp=0.0, arp_iv=0.0),
    1: dict(chs=PENTA, pad=0.95, bass=0.045, bell=4.20, decay=1.30, stab=0.0, stab_iv=0.0, arp=0.0, arp_iv=0.0),
    2: dict(chs=POWER, pad=0.45, bass=0.080, bell=2.60, decay=0.40, stab=0.055, stab_iv=0.24, arp=0.0, arp_iv=0.0),
    3: dict(chs=MINOR, pad=0.40, bass=0.110, bell=3.20, decay=0.55, stab=0.050, stab_iv=0.55, arp=0.0, arp_iv=0.0),
    4: dict(chs=MAJOR, pad=0.80, bass=0.055, bell=2.20, decay=1.10, stab=0.0, stab_iv=0.0, arp=0.045, arp_iv=0.30),
    5: dict(chs=MAJOR, pad=0.90, bass=0.050, bell=3.40, decay=1.60, stab=0.0, stab_iv=0.0, arp=0.055, arp_iv=0.22),
}

SCENES = (
    dict(name='采样 Piano', chords=MAJOR, pad=(1.0, 0.0, 0.0, 0.0), detune=0.0,
         pad_gain=0.009, arp=(1.0, 0.18), arp_gain=0.24, arp_rate=(1.5, 0.7),
         arp_decay=0.55, chord_seconds=8.0, sampler='piano'),
    dict(name='氛围 Ambient', chords=MAJOR, pad=(1.0, 0.18, 0.0, 0.0), detune=0.0,
         pad_gain=0.022, arp=(1.0, 0.18), arp_gain=0.090, arp_rate=(2.4, 0.9),
         arp_decay=0.55, chord_seconds=7.0),
    dict(name='拨弦 Pluck', chords=PENTA, pad=(1.0, 0.10), detune=0.0,
         pad_gain=0.022, arp=(1.0, 0.55, 0.22, 0.10), arp_gain=0.160,
         arp_rate=(0.62, 0.26), arp_decay=0.16, chord_seconds=6.0),
    dict(name='弦乐 Strings', chords=MINOR, pad=(1.0, 0.55, 0.32, 0.18, 0.09), detune=6.0,
         pad_gain=0.055, arp=(1.0, 0.25), arp_gain=0.080, arp_rate=(3.2, 1.6),
         arp_decay=0.90, chord_seconds=8.0),
    dict(name='电子 Synth', chords=SYNTH, pad=(1.0, 0.45, 0.30, 0.20, 0.12), detune=2.0,
         pad_gain=0.035, arp=(1.0, 0.40, 0.25, 0.12), arp_gain=0.150,
         arp_rate=(0.90, 0.32), arp_decay=0.28, chord_seconds=5.0),
    dict(name='采样 Kalimba', chords=PENTA, pad=(1.0, 0.30, 0.12, 0.05), detune=4.0,
         pad_gain=0.030, arp=(1.0, 0.18), arp_gain=0.36, arp_rate=(0.9, 0.45),
         arp_decay=0.55, chord_seconds=6.0, sampler='kalimba'),
    dict(name='氛围 Pad', chords=MAJOR, pad=(1.0, 0.30, 0.12, 0.05), detune=4.0,
         pad_gain=0.050, arp=(1.0, 0.18), arp_gain=0.120, arp_rate=(2.0, 0.8),
         arp_decay=0.65, chord_seconds=9.0, sampler='ambient'),
    dict(name='马林巴 Mallet', chords=PENTA, pad=(1.0, 0.10), detune=0.0,
         pad_gain=0.018, arp=(1.0, 0.55, 0.22, 0.10), arp_gain=0.220,
         arp_rate=(0.7, 0.3), arp_decay=0.20, chord_seconds=6.0, sampler='mallet'),
    dict(name='暗潮 DarkWave', chords=DARK, pad=(1.0, 0.45, 0.28, 0.18, 0.10), detune=2.2,
         pad_gain=0.030, arp=(1.0, 0.18), arp_gain=0.0, arp_rate=(2.0, 0.8),
         arp_decay=0.65, chord_seconds=9.0, sampler='kalimba', drone=0.028),
    dict(name='平滑合成 Smooth', chords=SYNTH, pad=(1.0, 0.45, 0.30, 0.20, 0.12), detune=2.0,
         pad_gain=0.040, arp=(1.0, 0.40, 0.25, 0.12), arp_gain=0.140,
         arp_rate=(1.0, 0.35), arp_decay=0.32, chord_seconds=6.0, sampler='smooth'),
    dict(name='合成贝斯 Bass', chords=POWER, pad=(1.0, 0.40, 0.20, 0.10), detune=0.0,
         pad_gain=0.020, arp=(1.0, 0.30), arp_gain=0.300,
         arp_rate=(0.55, 0.22), arp_decay=0.30, chord_seconds=6.0, sampler='bass'),
    dict(name='琶音主音 Lead', chords=SYNTH, pad=(1.0, 0.40, 0.25, 0.15), detune=2.0,
         pad_gain=0.030, arp=(1.0, 0.45, 0.25, 0.12), arp_gain=0.220,
         arp_rate=(1.2, 0.55), arp_decay=0.30, chord_seconds=5.0, sampler='lead'),
    dict(name='8-bit 芯片 Chip', chords=PENTA, pad=(1.0, 0.20, 0.08), detune=0.0,
         pad_gain=0.018, arp=(1.0, 0.50, 0.20, 0.08), arp_gain=0.300,
         arp_rate=(0.8, 0.30), arp_decay=0.18, chord_seconds=6.0, sampler='chip'),
    dict(name='金属击弦 Metal', chords=MINOR, pad=(1.0, 0.30, 0.15, 0.06), detune=3.0,
         pad_gain=0.022, arp=(1.0, 0.40, 0.18), arp_gain=0.260,
         arp_rate=(0.75, 0.28), arp_decay=0.22, chord_seconds=6.0, sampler='metal'),
    dict(name='迷幻 Psychedelic', chords=DARK, pad=(1.0, 0.60, 0.35, 0.18), detune=7.0,
         pad_gain=0.060, arp=(1.0, 0.30, 0.12), arp_gain=0.100,
         arp_rate=(2.2, 0.9), arp_decay=0.90, chord_seconds=9.0, drone=0.026),
)

IKEMBE_PATH = (r'D:\ProgramData\Ableton\Live 12 Suite\Resources\Core Library\Samples'
               r'\Multisamples\Ikembe\Ikembe A2.aif')
IKEMBE_ROOT = 110.0     # 采样本身的音高 A2

PIANO_DIR = (r'D:\ProgramData\Ableton\Live 12 Suite\Resources\Core Library\Samples'
             r'\Multisamples\Grand Piano')
PIANO_SAMPLES = (('C3', 130.81), ('C4', 261.63), ('C5', 523.25), ('B5', 987.77))

_NOTE_SEMI = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}


def note_to_hz(name):
    """'C4' / 'Bb0' / 'F#2' -> 频率 Hz。"""
    name = name.strip()
    i = 0
    letter = name[i].upper()
    i += 1
    semi = _NOTE_SEMI[letter]
    if i < len(name) and name[i] in '#b':
        semi += 1 if name[i] == '#' else -1
        i += 1
    octave = int(name[i:])
    midi = (octave + 1) * 12 + semi
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)

SYNTH_DIR = r'D:\ProgramData\Ableton\Live 12 Suite\Resources\Core Library\Samples\Multisamples\Synths'
MALLET_DIR = r'D:\ProgramData\Ableton\Live 12 Suite\Resources\Core Library\Samples\Multisamples\Mallet Guitar'

# Ambient Encounters: C1-C6 铺底采样
AMBIENT_SAMPLES = tuple((n, note_to_hz(n),
                         SYNTH_DIR + r'\Ambient Encounters\Ambient Encounters - ' + n + '.aif')
                        for n in ('C1', 'C2', 'C3', 'C4', 'C5'))

# Smooth Synth: C0-C5 平滑合成音
SMOOTH_SAMPLES = tuple((n, note_to_hz(n),
                        SYNTH_DIR + r'\Smooth Synth\Smooth Synth - ' + n + ' - 1.aif')
                       for n in ('C1', 'C2', 'C3', 'C4', 'C5'))

# Mallet Guitar: 马林巴吉他（WAV）
MALLET_NOTES = ('C2', 'C3', 'C4', 'E2', 'E3', 'Bb2', 'Bb3')
MALLET_SAMPLES = tuple((n, note_to_hz(n), MALLET_DIR + r'\Mallet Guitar ' + n + '.wav')
                       for n in MALLET_NOTES)

DRUM_DIR = r'D:\ProgramData\Ableton\Live 12 Suite\Resources\Core Library\Samples\Multisamples\Drum Machines\808'
KICK_PATH = DRUM_DIR + r'\Kick 808 Tone1.wav'
SNARE_PATH = DRUM_DIR + r'\Snare 808 Tone1.wav'
HAT_PATH = DRUM_DIR + r'\Cymbal 808 Tone1.wav'


def _ext80(raw):
    """AIFF 里 80 位扩展精度浮点，用来读采样率。"""
    sign = -1.0 if raw[0] & 0x80 else 1.0
    exponent = ((raw[0] & 0x7f) << 8) | raw[1]
    mantissa = int.from_bytes(raw[2:10], 'big')
    if exponent == 0 and mantissa == 0:
        return 0.0
    return sign * mantissa * 2.0 ** (exponent - 16383 - 63)


def load_aiff(path, target_rate=SAMPLE_RATE):
    """把 AIFF/AIFC 的 16/24 位 PCM 读成 48 kHz 单声道 float32。"""
    with open(path, 'rb') as handle:
        raw = handle.read()
    if raw[:4] != b'FORM':
        raise ValueError('不是 AIFF 文件')
    pos, frames, channels, bits, rate, ssnd = 12, 0, 1, 16, 0.0, None
    while pos + 8 <= len(raw):
        cid = raw[pos:pos + 4]
        size = int.from_bytes(raw[pos + 4:pos + 8], 'big')
        body = raw[pos + 8:pos + 8 + size]
        pos += 8 + size + (size & 1)
        if cid == b'COMM':
            channels = int.from_bytes(body[0:2], 'big')
            frames = int.from_bytes(body[2:6], 'big')
            bits = int.from_bytes(body[6:8], 'big')
            rate = _ext80(body[8:18])
        elif cid == b'SSND':
            ssnd = body[8:]
    if ssnd is None:
        raise ValueError('缺少音频数据')
    if bits == 24:
        triplets = np.frombuffer(ssnd[:frames * channels * 3], dtype=np.uint8).reshape(-1, 3)
        values = (triplets[:, 0].astype(np.int32) << 16 |
                  triplets[:, 1].astype(np.int32) << 8 | triplets[:, 2].astype(np.int32))
        values = np.where(values >= 8388608, values - 16777216, values)
        values = values.astype(np.float32) / 8388608.0
    else:
        values = np.frombuffer(ssnd[:frames * channels * 2], dtype='>i2').astype(np.float32) / 32768.0
    if channels > 1:
        values = values.reshape(-1, channels).mean(axis=1)
    if rate and abs(rate - target_rate) > 1.0:
        count = int(len(values) * target_rate / rate)
        values = np.interp(np.linspace(0, len(values) - 1, count),
                           np.arange(len(values)), values).astype(np.float32)
    return values.astype(np.float32)


def load_wav(path, target_rate=SAMPLE_RATE):
    """读 WAV PCM（16/24/32 位）成 48 kHz 单声道 float32。"""
    with wave.open(path, 'rb') as wf:
        channels = wf.getnchannels()
        frames = wf.getnframes()
        width = wf.getsampwidth()
        rate = wf.getframerate()
        raw = wf.readframes(frames)
    if width == 1:
        values = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 2:
        values = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768.0
    elif width == 3:
        triplets = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        values = (triplets[:, 0].astype(np.int32) |
                  (triplets[:, 1].astype(np.int32) << 8) |
                  (triplets[:, 2].astype(np.int32) << 16))
        values = np.where(values >= 8388608, values - 16777216, values).astype(np.float32) / 8388608.0
    elif width == 4:
        values = np.frombuffer(raw, dtype='<i4').astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f'不支持的 WAV 位宽: {width * 8}')
    if channels > 1:
        values = values.reshape(-1, channels).mean(axis=1)
    if rate and abs(rate - target_rate) > 1.0:
        count = int(len(values) * target_rate / rate)
        values = np.interp(np.linspace(0, len(values) - 1, count),
                           np.arange(len(values)), values).astype(np.float32)
    return values.astype(np.float32)


def load_sample(path, target_rate=SAMPLE_RATE):
    if path.lower().endswith('.wav'):
        return load_wav(path, target_rate)
    return load_aiff(path, target_rate)


def scan_multisample(folder):
    """扫描 Ableton 多采样文件夹，解析 '名字 - 音高.aif'，返回 (label, hz, path)。"""
    entries = []
    if not os.path.isdir(folder):
        return entries
    for fp in glob.glob(os.path.join(folder, '*.aif')):
        stem = os.path.splitext(os.path.basename(fp))[0]
        note = stem.split(' - ')[-1].strip()
        try:
            hz = note_to_hz(note)
        except Exception:
            continue
        entries.append((note, hz, fp))
    return entries


class SampleSet:
    """一组按音高分档的真实采样，播放时取最接近的一档，把变调控制在半个八度内。"""

    def __init__(self, entries):
        self.items = []
        self.error = ''
        for label, hz, path in entries:
            try:
                self.items.append((hz, load_sample(path)))
            except Exception as exc:
                self.error = f'{label} 读取失败：{exc}'
        self.items.sort(key=lambda item: item[0])

    def pick(self, freq):
        if not self.items:
            return None
        return min(self.items, key=lambda item: abs(math.log2(freq / item[0])))


SCENE_NAMES = tuple(scene['name'] for scene in SCENES)

GESTURES = {'open': '张开', 'fist': '握拳', 'point': '单指', 'peace': '比耶', 'other': '其他', 'none': '未见手'}


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def level_of(curl, base, peak):
    """How far this finger is from its straight baseline, 0..1 of its own range."""
    span = max(0.22, peak - base)
    t = clamp((curl - base) / span)
    t = clamp((t - 0.18) / 0.82)
    t = t * t * (3.0 - 2.0 * t)
    return 0.0 if t < 0.06 else t


def _ffmpeg_path():
    p = os.path.join(TOOLS_DIR, 'ffmpeg.exe')
    if os.path.exists(p):
        return p
    return shutil.which('ffmpeg')


def _convert_to_wav(path):
    """任意音频格式 → 48kHz 单声道 WAV（带缓存）。失败返回 None。"""
    exe = _ffmpeg_path()
    if not exe:
        return None
    cache = os.path.join(MUSIC_DIR, '.cache')
    os.makedirs(cache, exist_ok=True)
    out = os.path.join(cache, os.path.splitext(os.path.basename(path))[0] + '.wav')
    try:
        if (not os.path.exists(out)) or os.path.getmtime(out) < os.path.getmtime(path):
            subprocess.run([exe, '-y', '-i', path, '-vn', '-ac', '1', '-ar', str(SAMPLE_RATE),
                            '-sample_fmt', 's16', out],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=300, creationflags=0x08000000)
    except Exception:
        return None
    return out if os.path.exists(out) and os.path.getsize(out) > 1024 else None


class Synth:
    def __init__(self):
        # 默认完全静音：只有用户主动勾选才会发声，避免启动就有背景音
        self.enabled = False
        self.gain = 0.55
        self.master_vol = 0.62          # 总输出电平
        self.master_ceiling = 0.50      # 峰值上限，防止突然爆音
        self.auto = False   # 默认固定钢琴场景，不自动轮换到其他音色
        self.scene_index = 0
        self.error = ''
        self.output_device = None
        self._lock = threading.Lock()
        self.levels = [0.0] * 4
        self.base = [0.18] * 4       # 伸直基线，向下跟得快
        self.peak = [0.75] * 4       # 最近最弯的位置，向上跟得快
        self.openness = 1.0   # 默认全频直通，只有手势才染色
        self.pan = 0.5
        self.present = False
        self.minor = False
        self.gesture = 'none'
        # ---- 情感创作（自动氛围音乐，默认关闭）----
        self.emotion_on = False
        self.val = 0.5          # 情绪明暗 0=暗 1=亮
        self.arousal = 0.3      # 情绪激动 0=平静 1=激动
        self._emo_phase = [0.0] * 4
        self._emo_bass_phase = 0.0
        self._emo_level = 0.0
        self._emo_bell_t = 0.0
        self._emo_period = 2.5
        self._emo_tick = 0
        self._emo_bell_f = 0.0
        self._emo_bell_pos = 10.0
        self._emo_shimmer = 0.0
        self._emo_stab_t = 0.0
        self._emo_stab_pos = 10.0
        self._emo_stab_ix = 0
        self._emo_arp_t = 0.0
        self._emo_arp_pos = 10.0
        self._emo_arp_f = 0.0
        self._emo_arp_ix = 0
        self._emo_g = -1
        self._emo_g_prev = -1
        self._emo_xf = 1.0
        self._index = 0
        self._clock = 0
        self._scene_clock = 0
        self._t = 0.0
        self._pad_phase = [0.0] * 4
        self._pad_dphase = [0.0] * 4
        self._pad_freq = [261.63, 329.63, 392.00, 493.88]
        self._arp_phase = 0.0
        self._arp_env = 0.0
        self._arp_freq = 440.0
        self._arp_note = 0
        self._arp_clock = 0
        self._env = [0.0] * 4
        self._phase = [0.0] * 4
        self._master = 0.0
        self._delay = np.zeros(DELAY_SIZE)
        self._pos = 0
        self.sampler_error = ''
        self.sets = {
            'piano': SampleSet([(name, hz, PIANO_DIR + r'\GrandPiano ' + name + ' mf.aif')
                                for name, hz in PIANO_SAMPLES]),
            'kalimba': SampleSet([('A2', IKEMBE_ROOT, IKEMBE_PATH)]),
            'ambient': SampleSet(list(AMBIENT_SAMPLES)),
            'mallet': SampleSet(list(MALLET_SAMPLES)),
            'smooth': SampleSet(list(SMOOTH_SAMPLES)),
            'bass': SampleSet(scan_multisample(SYNTH_DIR + r'\Infected Bass')),
            'lead': SampleSet(scan_multisample(SYNTH_DIR + r'\ARP Poly Lead')),
            'chip': SampleSet(scan_multisample(SYNTH_DIR + r'\Byte Sized')),
            'metal': SampleSet(scan_multisample(SYNTH_DIR + r'\Metallic Love')),
        }
        errors = [item.error for item in self.sets.values() if item.error]
        if errors:
            self.sampler_error = '采样不可用：' + '; '.join(errors)
        # ---- 鼓机：稳定节拍底鼓 ----
        self.drums_enabled = False
        self.bpm = 120.0
        self._step_fired = False  # 上一音频块是否有 16 分步进
        self._drone_phase = 0.0    # 低音 drone 相位
        self._drum_bar = 0         # 4 小节循环计数
        self._drum_vel = {'kick': 1.0, 'snare': 1.0, 'hat': 1.0, 'openhat': 1.0}
        self._pv = []              # 预览音：录制时能听到自己弹的音符
        self._voices = {}          # 持续音：手不动也一直响，换音平滑滑过去
        self.midi_drums = None     # 设置后鼓改走 MIDI（Ableton），本地鼓静音
        # ---- 背景音轨（AI 生成的成品音乐）----
        self.music = None          # 单声道 float32，48kHz
        self.music_path = ''
        self.music_on = False
        self.perf_enabled = True          # 演奏层：仅自由模式（SYNTH / EMOTION）允许
        self.music_gain = 0.5
        self._music_pos = 0
        # 手势效果状态（Remix）
        self.eff_amount = 0.08
        self._lp_mono = 0.0
        self._echo_n = int(SAMPLE_RATE * 0.28)
        self._echo_buf = np.zeros(self._echo_n, dtype=np.float32)
        self._echo_pos = 0
        self._fx_depth = 1.0    # 平滑后的张开度（1.0 = 全干声/全频）
        self._fx_amt = 0.0      # 平滑后的效果强度（0 = 不加效果）
        # DJ 手势状态
        self.wrist_y = 0.5      # 手腕纵向位置：上方=高通，下方=低通
        self._wy_min = None     # 自动校准：你抬手到的最高点
        self._wy_max = None     # 自动校准：你放手到的最低点
        self.reverb_wet = 0.25   # 混响湿度（界面可调）
        self.delay_wet = 0.0     # 固定延迟量（界面可调）
        self.drama = 1.0          # 戏剧强度：所有效果的夸张倍数（界面可调 0–2）
        self.motion = 0.0        # 手部移动速度 0..1，用来推混响
        self._rv1 = np.zeros(int(0.043 * SAMPLE_RATE), dtype=np.float32)
        self._rv2 = np.zeros(int(0.089 * SAMPLE_RATE), dtype=np.float32)
        self._rv_i1 = 0; self._rv_i2 = 0; self._rv_damp = 0.0
        self.corner = None      # 四角预设：tape / riser / bass / gate
        self.corner_amt = 0.0
        self._gph = 0.0
        self.eq_fist = 0.0      # 握拳按住 → 中频 EQ kill
        self._eq = 0.0          # 平滑后的 EQ kill 量
        self.genre = 0              # 手指数风格：0无 1FILTER 2ROCK 3HIPHOP 4JAZZ 5CLASSICAL
        self._ga = 0.0              # 风格淡入淡出（切换时交叉淡化）
        self._gy = 0.5              # 平滑后的手腕位置：0=最高(最强) 1=最低
        self._sv_low = 0.0; self._sv_band = 0.0      # 1指 FILTER：状态变量共振滤波
        self._rk_lp = 0.0                            # 2指 ROCK：箱体低通
        self._hh_lp1 = 0.0; self._hh_lp2 = 0.0       # 3指 HIPHOP：两级重低通
        self._g_gate_ph = 0.0                        # ROCK/HIPHOP 门控相位（秒）
        self._ch_buf = np.zeros(2048, dtype=np.float32)  # 4指 JAZZ：合唱延迟线
        self._ch_pos = 0; self._ch_ph = 0.0
        self._jz_lp = 0.0                            # JAZZ 柔化低通
        self._sw_ph = -1.5707963267948966            # 5指 CLASSICAL：起伏相位（从弱起开始）
        self._rvw_boost = 0.0                        # CLASSICAL 给主链的额外混响
        self._nsx1 = 0.0; self._nsx2 = 0.0; self._nsy1 = 0.0; self._nsy2 = 0.0  # 握拳 EQ KILL 陷波状态
        self._st_len = int(SAMPLE_RATE * 0.5)    # 切片缓冲容量
        self._st_n = int(SAMPLE_RATE * 0.25)     # 循环长度（1/8 拍 @120bpm）
        self._st_buf = np.zeros(self._st_len, dtype=np.float32)
        self._st_w = 0
        self._st_r = 0
        self._st_g = 0.0        # 切片淡入淡出（0=原曲，1=完全冻结）
        self._st_silent = 0     # 切片静音看门狗计数
        self.stutter_on = False
        self._st_t0 = 0.0
        # 加法表演层：SOLO / 和弦 STAB / 鼓 FILL（叠在原曲上，不是“越做越小”）
        self._perf_notes = [dict(t=1e9, f=0.0, dur=0.0, amp=0.0, pan=0.5, ph=0.0) for _ in range(12)]
        self._perf_drums = []           # [(delay_s, name, vel)] 待触发的鼓点
        self._perf_dt = 0.0
        self._pdp = {'kick': -1, 'snare': -1, 'hat': -1, 'openhat': -1}
        self._pdv = {'kick': 1.0, 'snare': 1.0, 'hat': 1.0, 'openhat': 1.0}
        self._hp_mix = 0.0      # 高通/低通混合（避免切换爆音）
        self._hp_target = 0.0
        # 现场玩法
        self.scratch_rate = 0.0     # 搓碟速度（负数=倒放）；时间到点自动恢复原速
        self._scratch_until = 0.0
        self._quiet_blocks = 0      # 输出连续静音计数，用于自动恢复
        self.delay_throw = 0.0      # 甩手触发的回声量，自然衰减
        self._throw_s = 0.0
        self.drop = 0.0             # 双手握拳 → 音量瞬压
        self._drop_s = 0.0
        self._hp_lp = 0.0
        self._hp2 = 0.0
        self._lp2 = 0.0
        self._mid1 = 0.0
        self._mid2 = 0.0
        self._kick_t = 0.0   # 最近一次底鼓触发（monotonic）
        self._snare_t = 0.0  # 最近一次军鼓触发
        self._drum = {}
        try:
            self._drum['kick'] = load_wav(KICK_PATH)
            self._drum['snare'] = load_wav(SNARE_PATH)
            # 闭镲：取镲片起始段并加快速衰减，模拟 hi-hat
            cym = load_wav(HAT_PATH)
            hat_len = int(SAMPLE_RATE * 0.06)   # 60ms 闭镲
            hat = cym[:min(hat_len, len(cym))].copy()
            env = np.exp(-np.linspace(0, 12, len(hat))).astype(np.float32)
            hat *= env
            self._drum['hat'] = hat
            # 开镲（用于强拍）：镲片全长但加中等衰减
            open_len = int(SAMPLE_RATE * 0.25)
            op = cym[:min(open_len, len(cym))].copy()
            op_env = np.exp(-np.linspace(0, 5, len(op))).astype(np.float32)
            op *= op_env
            self._drum['openhat'] = op
            self._drum_error = ''
        except Exception as exc:
            self._drum_error = f'鼓采样读取失败：{exc}'
        # 三个鼓的播放指针（>0 表示正在播放）
        self._drum_ptr = {'kick': -1, 'snare': -1, 'hat': -1, 'openhat': -1}
        self._drum_step = 0
        self._drum_accum = 0.0
        self._samp_arp = dict(ptr=0.0, ratio=1.0, active=False, data=None)
        self._mel = [dict(ptr=0.0, ratio=1.0, active=False, level=0.0, data=None) for _ in range(4)]
        self._sd = None
        self._stream = None

    # ---- control side, called from the vision thread ---------------------
    def set_wrist(self, y):
        """记录手腕高度，并自动校准上下限，保证 HP / LP 两端都够得着。"""
        self.wrist_y = float(y)
        if self._wy_min is None:
            self._wy_min, self._wy_max = self.wrist_y - 0.15, self.wrist_y + 0.15
        self._wy_min = min(self.wrist_y, self._wy_min + 0.0008)
        self._wy_max = max(self.wrist_y, self._wy_max - 0.0008)
        if self._wy_max - self._wy_min < 0.30:
            center = 0.5 * (self._wy_min + self._wy_max)
            self._wy_min, self._wy_max = center - 0.15, center + 0.15
    def filter_amounts(self):
        """返回 (mode, 强度)；mode 为 'HP' / 'LP' / None。"""
        if self._wy_min is None or self._wy_max is None:
            return None, 0.0
        span = max(0.001, self._wy_max - self._wy_min)
        pos = (self.wrist_y - self._wy_min) / span      # 0=手抬到最高，1=手放到最低
        zone = (0.5 - pos) * 3.2
        if zone > 0.06:
            return 'HP', min(1.0, zone)
        if zone < -0.06:
            return 'LP', min(1.0, -zone)
        return None, 0.0
    def preview_note(self, note, velocity=100):
        """录制/伴奏试听时本地发声，让你听得见自己弹的音。"""
        self._pv.append({'f': 440.0 * 2 ** ((note - 69) / 12.0), 'age': 0.0,
                         'g': 0.14 * max(0.25, min(1.0, velocity / 127.0))})
        del self._pv[:-10]
    def _pv_block(self, frames):
        """渲染预览音（独立混音，不经过旋律层的音量门控）。"""
        idx = np.arange(frames, dtype=np.float32) / SAMPLE_RATE
        out = np.zeros(frames, dtype=np.float32)
        for v in list(self._pv):
            t = idx + v['age']
            env = np.exp(-3.2 * t).astype(np.float32)
            sig = (np.sin(2 * np.pi * v['f'] * t)
                   + 0.42 * np.sin(4 * np.pi * v['f'] * t)
                   + 0.20 * np.sin(6 * np.pi * v['f'] * t)).astype(np.float32) * env * v['g']
            out += sig
            v['age'] += frames / SAMPLE_RATE
            if v['age'] > 0.9:
                self._pv.remove(v)
        return out
    def voice_on(self, note, velocity=100):
        """持续音：手不动时也一直响，换音时平滑滑到新音高。"""
        note = max(12, min(108, int(note)))
        f = 440.0 * 2 ** ((note - 69) / 12.0)
        g = 0.085 * max(0.2, min(1.0, velocity / 127.0))
        v = self._voices.get(note)
        if v is None:
            self._voices[note] = {'f': f, 'phase': 0.0, 'g': 0.0, 'tg': g, 'age': 0.0}
        else:
            v['f'] = f
            v['tg'] = g
            v['age'] = 0.0      # 重新触发=重新击弦，每个音都有钢琴的起音
        while len(self._voices) > 12:
            self._voices.pop(next(iter(self._voices)))
    def melody_on(self, note, velocity=100):
        """旋律单音通道：同一时刻永远只有这一个旋律音，换音直接滑过去。"""
        note = max(12, min(108, int(note)))
        f = 440.0 * 2 ** ((note - 69) / 12.0)
        g = 0.085 * max(0.2, min(1.0, velocity / 127.0))
        v = self._voices.get(-1)
        if v is None:
            self._voices[-1] = {'f': f, 'phase': 0.0, 'g': 0.0, 'tg': g, 'age': 0.0}
        else:
            v['f'] = f
            v['tg'] = g
            v['age'] = 0.0
    def melody_off(self):
        v = self._voices.get(-1)
        if v is not None:
            v['tg'] = 0.0
    def voice_off(self, note):
        v = self._voices.get(int(note))
        if v is not None:
            v['tg'] = 0.0
    def voices_off(self):
        for v in self._voices.values():
            v['tg'] = 0.0
    def _voice_block(self, frames):
        """把持续音渲染成一个块：钢琴式击弦（快起音 + 指数衰减），手不动也不断。"""
        idx = np.arange(frames, dtype=np.float32)
        out = np.zeros(frames, dtype=np.float32)
        for n, v in list(self._voices.items()):
            k = 0.35 if v['tg'] > v['g'] else 0.22   # 收音要快，避免换音时多个音叠在一起
            v['g'] += (v['tg'] - v['g']) * k
            age = v.get('age', 0.0)
            t = age + idx / SAMPLE_RATE
            # 击弦后指数衰减，保留 30% 余音：像钢琴，又不会手一停就没声
            env = (0.70 * np.exp(-1.5 * t) + 0.30).astype(np.float32)
            ph = v['phase'] + idx * (2 * np.pi * v['f'] / SAMPLE_RATE)
            sig = (np.sin(ph) + 0.55 * np.sin(2 * ph)
                   + 0.30 * np.sin(3 * ph) + 0.12 * np.sin(4 * ph))
            out += (sig.astype(np.float32) * env * v['g'])
            v['phase'] = float(ph[-1]) % (2 * np.pi)
            v['age'] = float(t[-1]) + 1.0 / SAMPLE_RATE
            if v['tg'] <= 0.0 and v['g'] < 0.0015:
                self._voices.pop(n, None)
        return out
    def update(self, curls, pan=None, present=True):
        targets = []
        for i, curl in enumerate(curls[:4]):
            if curl < self.base[i]:
                self.base[i] += 0.30 * (curl - self.base[i])
            else:
                self.base[i] += 0.004 * (curl - self.base[i])
            if curl > self.peak[i]:
                self.peak[i] += 0.35 * (curl - self.peak[i])
            else:
                self.peak[i] += 0.010 * (curl - self.peak[i])
            targets.append(level_of(curl, self.base[i], self.peak[i]) if self.enabled else 0.0)
        if pan is not None:
            self.pan += 0.20 * (clamp(pan) - self.pan)
        gesture = self._gesture(targets) if present else 'none'
        if gesture in ('open', 'peace'):
            self.minor = False
        elif gesture == 'fist':
            self.minor = True
        self.openness += 0.15 * (1.0 - sum(targets) / 4.0 - self.openness)
        with self._lock:
            self.levels = targets
            self.present = present
            self.gesture = gesture

    def release(self):
        """No hand in frame: melody rests, the background keeps playing."""
        # 手离开后效果归零，避免停在低通/高通里把鼓闷住
        self.eq_fist = 0.0
        self.genre = 0
        self.corner = None; self.corner_amt = 0.0
        self.pan = 0.5
        self.stutter_on = False; self._st_r = 0; self._st_buf.fill(0.0); self._st_w = 0
        self.scratch_rate = 1.0; self._scratch_until = 0.0
        self.wrist_y = 0.5
        self._wy_min = None; self._wy_max = None
        self._hp_target = 0.0
        self.openness += 0.04 * (1.0 - self.openness)
        with self._lock:
            self.levels = [0.0] * 4
            self.present = False
            self.gesture = 'none'

    @staticmethod
    def _gesture(levels):
        ext = [level < 0.22 for level in levels]
        if all(ext):
            return 'open'
        if not any(ext):
            return 'fist'
        if ext[0] and ext[1] and not ext[2] and not ext[3]:
            return 'peace'
        if ext[0] and not any(ext[1:]):
            return 'point'
        return 'other'

    def list_music(self):
        try:
            return sorted(f for f in os.listdir(TRACK_DIR)
                          if f.lower().endswith(('.wav', '.aif', '.aiff', '.mp3', '.flac', '.m4a'))
                          and not f.startswith('_'))
        except Exception:
            return []

    def load_music(self, name):
        """加载 assets/music 下的成品音轨，归一化后循环播放。返回 (ok, 说明)。"""
        if not name:
            return False, '没有可用的音轨文件'
        path = name if os.path.isabs(name) else os.path.join(TRACK_DIR, name)
        if not os.path.exists(path):
            return False, '文件不存在：' + name
        try:
            src = path
            if os.path.splitext(path)[1].lower() not in ('.wav', '.aif', '.aiff'):
                src = _convert_to_wav(path)   # MP3/FLAC/M4A → 48k 单声道 WAV
                if not src:
                    return False, '无法解码该格式（缺少 ffmpeg）'
            data = load_sample(src)
        except Exception as exc:
            return False, '读取失败：' + str(exc)
        if data is None or len(data) < SAMPLE_RATE / 2:
            return False, '音轨太短或为空'
        peak = float(np.max(np.abs(data))) or 1.0
        data = (data / peak * 0.85).astype(np.float32)
        self._echo_buf.fill(0.0)
        self._echo_pos = 0
        self._lp_mono = 0.0
        self._lp2 = 0.0
        self._hp_lp = 0.0
        self._hp2 = 0.0
        self._mid1 = 0.0
        self._mid2 = 0.0
        self._fx_depth = 1.0
        self._fx_amt = 0.0
        self.stutter_on = False
        self._st_g = 0.0
        self._st_silent = 0
        self._st_buf.fill(0.0)
        self._st_w = 0
        self._st_r = 0
        self._hp_target = 0.0
        self.scratch_rate = 1.0
        self._scratch_until = 0.0
        self._quiet_blocks = 0
        self.genre = 0
        self._ga = 0.0
        self.delay_throw = 0.0
        self._throw_s = 0.0
        self.drop = 0.0
        self._drop_s = 0.0
        with self._lock:
            self.music = data
            self.music_path = path
            self._music_pos = 0
        return True, f'{os.path.basename(path)} · {len(data) / SAMPLE_RATE:.1f} 秒'

    def _limit(self, x):
        """总输出软限幅：压到峰值上限，避免突然爆音。"""
        x = x * self.master_vol
        return np.clip(np.tanh(x * 1.1), -self.master_ceiling, self.master_ceiling)

    def _fx_process(self, seg, vol_scale=None):
        """原曲经过手势驱动的 DJ 效果链：低通/高通 → EQ kill → 回声 → 切片。"""
        n = len(seg)
        fs = SAMPLE_RATE
        if self.stutter_on and time.time() - getattr(self, '_st_t0', 0.0) > 3.0:
            self.stutter_on = False       # 切片最多 3 秒，避免变成听起来像故障的死循环
            self._st_t0 = 0.0
        depth_t = max(0.0, min(1.0, self.openness))   # 张开度：滤波开合
        px = max(0.0, min(1.0, self.pan))             # 左右：声像
        amt_t = max(0.0, min(1.0, self.eff_amount))   # 手指弯曲量：效果强度
        eq_t = max(0.0, min(1.0, self.eq_fist))
        wy = max(0.0, min(1.0, self.wrist_y))

        # 参数平滑（避免拉链噪声）
        self._fx_depth += 0.25 * (depth_t - self._fx_depth)
        self._fx_amt += 0.15 * (amt_t - self._fx_amt)
        self._eq += 0.30 * (eq_t - self._eq)
        depth = max(0.0, min(1.0, self._fx_depth))
        amt = max(0.0, min(1.0, self._fx_amt))
        eq = max(0.0, min(1.0, self._eq))

        # 手的高度直接驱动滤波：越靠上→高通越狠，越靠下→低通越狠，中间≈原声
        # 截止频率只由位置决定（不依赖握拳），握拳只是把同样的位置推得更彻底
        if self._wy_min is None:
            self.set_wrist(wy)
        span = max(0.001, self._wy_max - self._wy_min)
        pos = (wy - self._wy_min) / span             # 0=你抬到的最高点，1=你放到的最低点
        zone = (0.5 - pos) * 3.2                     # +1.6(最高点) → -1.6(最低点)
        hp_amt = max(0.0, min(1.0, zone))
        lp_amt = max(0.0, min(1.0, -zone))
        self._hp_target = 1.0 if hp_amt >= lp_amt else 0.0
        self._hp_mix += 0.10 * (self._hp_target - self._hp_mix)
        mix = max(0.0, min(1.0, self._hp_mix))
        drama = max(0.0, min(2.0, getattr(self, 'drama', 1.0)))
        hp_amt = min(1.0, hp_amt * drama)
        lp_amt = min(1.0, lp_amt * drama)
        if self.genre:
            hp_amt = 0.0; lp_amt = 0.0   # 风格模式下，手的高度只驱动风格参数
        strength = 0.95 + 0.05 * (1.0 - depth)       # 张开 0.95 → 握拳 1.0（滤波更极端）
        fc_hp = 70.0 * (45.0 ** (hp_amt * strength))   # 顶部最高约 3.1kHz，保留可听内容
        fc_lp = 18000.0 * (0.028 ** (lp_amt * strength))  # 底部最低约 500Hz，闷但不死
        if self.emotion_on:
            # 氛围声本身只有低频泛音，高通封顶，避免手抬到顶就完全静音
            fc_hp = min(fc_hp, 2400.0)
        k_hp = 1.0 - math.exp(-2.0 * math.pi * fc_hp / fs)
        k_lp = 1.0 - math.exp(-2.0 * math.pi * fc_lp / fs)
        # EQ kill（握拳）：陷波中心 700Hz，Q=0.9，把人声/中频“抽空”但不产生反相噪音
        _nw = 2.0 * math.pi * 700.0 / fs
        _nwc = math.cos(_nw); _nal = math.sin(_nw) / (2.0 * 0.9)
        _na0 = 1.0 + _nal
        nb0 = 1.0 / _na0; nb1 = -2.0 * _nwc / _na0; nb2 = 1.0 / _na0
        na1 = -2.0 * _nwc / _na0; na2 = (1.0 - _nal) / _na0
        # 手指数风格效果：1 FILTER / 2 ROCK / 3 HIPHOP / 4 JAZZ / 5 CLASSICAL
        self._ga += 0.09 * ((1.0 if self.genre else 0.0) - self._ga)
        self._gy += 0.20 * (pos - self._gy)
        ga = max(0.0, min(1.0, self._ga))
        gy = max(0.0, min(1.0, self._gy))      # 0=手抬到最高（最强）1=最低
        gi = 1.0 - gy
        self._rvw_boost = 0.0
        eqm = min(1.0, eq)                     # 握拳挖中频，系数封顶 1.0

        # ---- 四个角 = 四种表演预设 ----
        ca = max(0.0, min(1.0, self.corner_amt))
        corner = self.corner if ca > 0.02 else None
        gate = None
        wet_add = 0.0; rvw_add = 0.0
        if corner == 'riser':                          # 右上：上升音 + 混响推满
            hp_amt = max(hp_amt, ca)
            mix = max(mix, ca)
            fc_hp = 70.0 * (45.0 ** ca)               # 扫到约 3.1kHz，上升感但不刺耳
            k_hp = 1.0 - math.exp(-2.0 * math.pi * fc_hp / fs)
            rvw_add = max(rvw_add, 0.65 * ca)
        elif corner == 'bass':                         # 左下：重低通 + 延迟
            lp_amt = max(lp_amt, 0.85 * ca)
            wet_add = max(wet_add, 0.45 * ca)
        elif corner == 'gate':                         # 右下：12Hz 节奏门，几乎全断
            tt = (np.arange(n) + self._gph) / fs
            gate = np.where(np.sin(2.0 * np.pi * 8.0 * tt) > 0.0,
                            1.0 - min(0.85, 0.85 * ca * drama), 1.0).astype(np.float32)
            self._gph = (self._gph + n) % fs

        lp = self._lp_mono
        nsx1 = self._nsx1; nsx2 = self._nsx2; nsy1 = self._nsy1; nsy2 = self._nsy2
        lp2 = self._lp2
        hlp = self._hp_lp
        hp2 = self._hp2
        m1 = self._mid1
        m2 = self._mid2
        buf = self._echo_buf
        pos = self._echo_pos
        D = self._echo_n
        rv1 = self._rv1; rv2 = self._rv2
        ri1 = self._rv_i1; ri2 = self._rv_i2; damp = self._rv_damp
        st = self._st_buf
        L = self._st_n
        sw = self._st_w
        sr = self._st_r
        st_on = self.stutter_on
        stg = self._st_g
        # ---- 滤波段：高/低通 + 握拳陷波 → mid ----
        mid = np.empty(n, dtype=np.float32)
        xin = seg.astype(np.float32)
        for i in range(n):
            x = float(xin[i])
            hlp += k_hp * (x - hlp)
            hp2 += k_hp * (hlp - hp2)                      # 两级低通相减 → 12dB/oct 高通，切得更干净
            hpv = x - hp2
            lp += k_lp * (x - lp)
            lp2 += k_lp * (lp - lp2)                       # 12dB/oct 低通
            lpv = lp2 + (x - lp2) * (0.98 * depth * (1.0 - lp_amt))  # 越往下/越握拳，高频越少
            y = hpv * mix + lpv * (1.0 - mix)
            if eqm > 0.01:                   # 握拳 = EQ KILL：陷波挖中频，干净无反相噪音
                nv = nb0 * y + nb1 * nsx1 + nb2 * nsx2 - na1 * nsy1 - na2 * nsy2
                nsx2 = nsx1; nsx1 = y; nsy2 = nsy1; nsy1 = nv
                y = y * (1.0 - 0.85 * eqm) + nv * (0.85 * eqm)
            mid[i] = y
        # ---- 手指数风格效果（五种差异明显的声音）----
        if ga > 0.01:
            g = int(self.genre)
            if g == 1:                     # 1 指 FILTER：状态变量共振低通扫频
                fc = 230.0 * (41.3 ** (1.0 - gy))
                f1 = 2.0 * math.sin(math.pi * min(fc, 9000.0) / fs)
                dq = 1.0 / (1.2 + 2.2 * gi)
                svlo = self._sv_low; svba = self._sv_band
                for i in range(n):
                    x = float(mid[i])
                    svlo += f1 * svba
                    shi = x - svlo - dq * svba
                    svba += f1 * shi
                    y = svlo + 0.25 * svba
                    mid[i] = x * (1.0 - ga) + y * ga
                self._sv_low = svlo; self._sv_band = svba
            elif g == 2:                   # 2 指 ROCK：归一化软失真 + 箱体 + 闷音断奏
                drive = (1.10 + 0.70 * gi) if self.emotion_on else (1.7 + 2.6 * gi)
                norm = 1.0 / math.tanh(drive)
                k_rk = 1.0 - math.exp(-2.0 * math.pi * (7200.0 if self.emotion_on else 4300.0) / fs)
                rkl = 0.40 if self.emotion_on else 1.0
                rlp = self._rk_lp
                gph = self._g_gate_ph
                gdep = 0.0 if self.emotion_on else 0.48 * ga * (0.30 + 0.70 * gi)
                for i in range(n):
                    x = float(mid[i])
                    y = math.tanh(x * drive) * norm
                    rlp += k_rk * (y - rlp)
                    y = rlp * 1.15
                    gph += 1.0 / fs
                    chug = math.tanh(math.sin(44.0 * gph) * 7.0) * 0.5 + 0.5   # 7.0Hz 断奏
                    y *= (1.0 - gdep) + gdep * chug
                    mid[i] = x * (1.0 - ga) + (x * (1.0 - rkl) + y * rkl) * ga
                self._rk_lp = rlp; self._g_gate_ph = gph
            elif g == 3:                   # 3 指 HIPHOP：重低通 Sub + 半速切碎
                fc = 640.0 - 400.0 * gi
                k_hh = 1.0 - math.exp(-2.0 * math.pi * fc / fs)
                h1 = self._hh_lp1; h2 = self._hh_lp2
                gph = self._g_gate_ph
                cdep = 0.0 if self.emotion_on else 0.62 * ga * (0.30 + 0.70 * gi)
                for i in range(n):
                    x = float(mid[i])
                    h1 += k_hh * (x - h1)
                    h2 += k_hh * (h1 - h2)
                    y = h2 * (1.0 + 0.9 * ga)
                    gph += 1.0 / fs
                    chop = math.tanh(math.sin(21.4 * gph) * 9.0) * 0.5 + 0.5   # 3.4Hz 切碎
                    y *= (1.0 - cdep) + cdep * chop
                    mid[i] = x * (1.0 - ga) + y * ga
                self._hh_lp1 = h1; self._hh_lp2 = h2; self._g_gate_ph = gph
            elif g == 4:                   # 4 指 JAZZ：慢合唱 + 暗色柔化
                k_jz = 1.0 - math.exp(-2.0 * math.pi * 3600.0 / fs)
                jlp = self._jz_lp
                cbuf = self._ch_buf; cpos = self._ch_pos; cph = self._ch_ph
                cstep = 2.0 * math.pi * 0.38 / fs
                cmix = ga * (0.18 + 0.35 * gi)
                for i in range(n):
                    x = float(mid[i])
                    cbuf[cpos] = x
                    cph += cstep
                    if cph > 6.283185307179586: cph -= 6.283185307179586
                    rd = cpos - int(470.0 + 330.0 * math.sin(cph))
                    if rd < 0: rd += 2048
                    y = x + (float(cbuf[rd]) - x) * cmix
                    jlp += k_jz * (y - jlp)
                    y = y * (1.0 - 0.50 * ga) + jlp * (0.50 * ga)
                    mid[i] = x * (1.0 - ga) + y * ga
                    cpos += 1
                    if cpos >= 2048: cpos = 0
                self._ch_pos = cpos; self._ch_ph = cph; self._jz_lp = jlp
            elif g == 5:                   # 5 指 CLASSICAL：管弦起伏 + 大厅混响
                sph = self._sw_ph
                sstep = 2.0 * math.pi * 0.32 / fs
                sdep = 0.34 * ga * (0.40 + 0.60 * gi)
                for i in range(n):
                    x = float(mid[i])
                    sph += sstep
                    if sph > 3.141592653589793: sph -= 6.283185307179586
                    mid[i] = x * (1.0 - sdep * (0.5 + 0.5 * math.sin(sph)))
                self._sw_ph = sph
                self._rvw_boost = 0.42 * ga
        # 甩手回声 / 混响 / drop（在风格之后计算，CLASSICAL 才能把混响推大）
        self._throw_s += 0.12 * (min(1.0, self.delay_throw) - self._throw_s)
        self.delay_throw *= 0.994
        throw = max(0.0, min(1.0, self._throw_s))
        wet = min(0.95, self.delay_wet + 0.55 * drama * (amt ** 1.5) + 0.85 * throw + wet_add)
        rvw = max(0.0, min(0.78, (self.reverb_wet + 0.55 * self.motion) * drama + rvw_add + self._rvw_boost))
        fb = min(0.60, 0.16 + 0.30 * amt + 0.22 * throw)
        self._drop_s += 0.12 * (max(0.0, min(1.0, self.drop)) - self._drop_s)
        drop = self._drop_s
        # ---- 空间段：回声 → 混响 → 切片 → out ----
        out = np.empty(n, dtype=np.float32)
        for i in range(n):
            y = float(mid[i])
            old = float(buf[pos])
            buf[pos] = y + old * fb
            pos += 1
            if pos >= D:
                pos = 0
            y = y + old * wet
            if rvw > 0.01:                                # 混响：两条反馈延迟 + 阻尼
                d1 = float(rv1[ri1]); d2 = float(rv2[ri2])
                damp += 0.30 * (d1 - damp)
                rv1[ri1] = y + 0.60 * damp
                rv2[ri2] = y + 0.50 * d2
                ri1 += 1
                if ri1 >= len(rv1): ri1 = 0
                ri2 += 1
                if ri2 >= len(rv2): ri2 = 0
                y = y + 0.55 * rvw * d1 + 0.45 * rvw * d2
            if st_on:
                sx = float(st[sr])                  # 冻结并循环最近 0.12s
                sr += 1
                if sr >= L:
                    sr = 0
            else:
                st[sw] = y
                sw += 1
                if sw >= L:
                    sw = 0
                sx = y
            stg += 0.004 * ((1.0 if st_on else 0.0) - stg)      # 约 10ms 淡入淡出，避免爆音
            y = y * (1.0 - stg) + sx * stg
            out[i] = y
        # 看门狗：切片循环如果一直是静音（冻结到了空白处），自动关掉，避免“突然没声音”
        if st_on:
            if float(np.max(np.abs(out))) < 0.004:
                self._st_silent += 1
                if self._st_silent > 40:
                    self.stutter_on = False
                    self._st_silent = 0
                    stg = 0.0
            else:
                self._st_silent = 0
        self._st_g = stg
        self._lp_mono = lp
        self._lp2 = lp2
        self._hp_lp = hlp
        self._hp2 = hp2
        self._mid1 = m1
        self._mid2 = m2
        self._echo_pos = pos
        self._st_w = sw
        self._st_r = sr
        self._rv_i1 = ri1; self._rv_i2 = ri2; self._rv_damp = damp
        self._nsx1 = nsx1; self._nsx2 = nsx2; self._nsy1 = nsy1; self._nsy2 = nsy2
        if gate is not None:
            out *= gate                            # 节奏门（右下角）

        # 只在低通真正介入时补低频，中间区不再无故放大
        g = (0.88 + 0.12 * depth) * (1.0 + 0.60 * lp_amt * (1.0 - depth)) * (1.0 + 1.10 * hp_amt)
        base_gain = self.music_gain if vol_scale is None else vol_scale
        vol = base_gain * g * (1.0 - 0.92 * drop)
        # 软限幅 + 硬声像（左右各砍到接近单声道）
        left = np.clip(out * vol * (1.05 - 0.90 * px), -0.98, 0.98)
        right = np.clip(out * vol * (0.15 + 0.90 * px), -0.98, 0.98)
        # 自动恢复：持续约 1 秒无输出就清掉所有可能“卡死”的效果，保证不会一直没声音
        if self.music_on:
            if float(np.max(np.abs(left))) < 0.002:
                self._quiet_blocks += 1
                if self._quiet_blocks > 90:
                    self.scratch_rate = 1.0; self._scratch_until = 0.0
                    self.stutter_on = False; self._st_silent = 0
                    self.drop = 0.0; self.eq_fist = 0.0
                    self._quiet_blocks = 0
            else:
                self._quiet_blocks = 0
        return left, right

    def toggle_stutter(self):
        """切换节拍切片循环；开启时从当前时刻开始冻结循环。"""
        if not self.stutter_on:
            # 只检查“最近 _st_n 个样本”，缓冲里没内容就别冻结，否则会一直循环无声
            seg = self._st_buf[np.mod(np.arange(self._st_w - self._st_n, self._st_w), self._st_len)]
            if float(np.sqrt(np.mean(seg ** 2))) < 0.002:
                return False
        self.stutter_on = not self.stutter_on
        self._st_t0 = time.time() if self.stutter_on else 0.0
        if self.stutter_on:
            self._st_r = (self._st_w - self._st_n) % self._st_len   # 从最近 0.25s 开始循环
        else:
            self._st_buf.fill(0.0)
            self._st_w = 0
        return self.stutter_on

    def set_repeat(self, seconds):
        """设定切片循环长度（秒）并开启。"""
        self._st_n = int(max(0.02, min(0.5, seconds)) * SAMPLE_RATE)
        seg = self._st_buf[np.mod(np.arange(self._st_w - self._st_n, self._st_w), self._st_len)]
        if float(np.sqrt(np.mean(seg ** 2))) < 0.002:
            return False          # 缓冲是空的，不要冻结成静音
        self._st_r = (self._st_w - self._st_n) % self._st_len   # 保留刚播过的这段，不要清空
        self._st_g = 0.0
        self.stutter_on = True
        return self.stutter_on

    def trigger_throw(self, amount=1.0):
        """甩手 → 回声甩出去（音量自然衰减）。"""
        self.delay_throw = max(self.delay_throw, min(1.0, amount))

    def set_drop(self, on):
        """双手握拳 → 音量瞬压（DJ drop）。"""
        self.drop = 1.0 if on else 0.0

    # ---- 加法表演层：演奏类效果（SOLO / 和弦 / 鼓 fill）--------------------
    def _free_voice(self):
        return max(self._perf_notes, key=lambda v: v['t'])

    def trigger_solo(self, strength=1.0):
        """一段上行再翻八度下行的即兴 SOLO，直接叠在原曲上演奏。"""
        chord = self.chord_table()[self._index % 4][1]
        seq = (0, 1, 2, 3, 3, 2, 1, 0, 2, 3)
        step = 0.20
        for i, idx in enumerate(seq):
            f = float(chord[idx % 4])
            if i >= 4:
                f *= 2.0                       # 后半句翻高八度，像真的在弹
            v = self._free_voice()
            v.update(t=-i * step, f=f, dur=0.60, amp=0.20 * strength,
                     pan=0.18 + 0.64 * (idx / 3.0), ph=(i * 1.9) % 6.283)
        return True

    def trigger_stab(self, strength=1.0):
        """和弦重击：三个音同时砸下，短促有力。"""
        chord = self.chord_table()[self._index % 4][1]
        for i in range(3):
            v = self._free_voice()
            v.update(t=0.0, f=float(chord[i]) * 2.0, dur=0.45,
                     amp=0.17 * strength, pan=0.25 + 0.25 * i, ph=(i * 2.1) % 6.283)
        return True

    def trigger_fill(self, strength=1.0):
        """鼓 fill：军鼓滚奏 + 底鼓推进，用来加花。"""
        if not self._drum:
            return False
        self._perf_dt = 0.0
        self._perf_drums = [(0.0, 'kick', 0.9 * strength)]
        self._perf_drums += [(0.06 + i * 0.055, 'snare', 0.55 + 0.40 * (i % 2)) for i in range(9)]
        self._perf_drums.append((0.40, 'kick', 0.7 * strength))
        self._perf_drums.append((0.46, 'openhat', 0.7 * strength))
        return True

    def stop_perf(self):
        """立刻停掉所有演奏层（CLEAR FX 用）。"""
        for v in self._perf_notes:
            v['t'] = 1e9
            v['dur'] = 0.0
        self._perf_drums = []
        self._pdp = {k: -1 for k in self._pdp}

    def _perf_block(self, frames):
        """把当前正在发声的 SOLO / STAB / FILL 渲染成一个块。"""
        mono = np.zeros(frames, dtype=np.float32)
        notes_on = any(v['t'] < v['dur'] for v in self._perf_notes)
        drums_on = bool(self._perf_drums) or any(p >= 0 for p in self._pdp.values())
        if not notes_on and not drums_on:
            return mono
        fs = SAMPLE_RATE
        n = np.arange(frames, dtype=np.float64) / fs
        acc = np.zeros(frames, dtype=np.float64)
        for v in self._perf_notes:
            if v['t'] >= v['dur']:
                continue
            t = v['t'] + n
            mask = t >= 0.0                     # 还没到入场时刻的样本静音（不要整块跳过）
            if not mask.any():
                v['t'] += frames / fs
                continue
            t = np.minimum(np.maximum(t, 0.0), v['dur'])
            env = np.exp(-t / max(0.08, v['dur'] * 0.40)) * np.minimum(1.0, t / 0.007)
            # 结尾强制淡出到 0，否则音符被切断会产生“咔哒”声（听起来像噪音）
            env *= np.clip((v['dur'] - t) / max(0.02, 0.14 * v['dur']), 0.0, 1.0)
            env *= mask
            w = 2.0 * math.pi * v['f']
            sig = (np.sin(w * t + v['ph']) + 0.30 * np.sin(2.0 * w * t + v['ph'])
                   + 0.12 * np.sin(3.0 * w * t + v['ph']) + 0.05 * np.sin(5.0 * w * t + v['ph']))
            acc += sig * env * v['amp'] * (1.0 + 0.35 * v['pan'])
            v['t'] += frames / fs
        if self._perf_drums:
            self._perf_dt += frames / fs
            while self._perf_drums and self._perf_drums[0][0] <= self._perf_dt:
                _, name, vel = self._perf_drums.pop(0)
                self._pdp[name] = 0
                self._pdv[name] = vel
        for name in ('kick', 'snare', 'hat', 'openhat'):
            data = self._drum.get(name) if self._drum else None
            p = self._pdp.get(name, -1)
            if data is None or p < 0:
                self._pdp[name] = -1
                continue
            avail = len(data) - p
            if avail <= 0:
                self._pdp[name] = -1
                continue
            seg = data[p:p + frames]
            if len(seg) < frames:
                pad = np.zeros(frames, dtype=np.float32)
                pad[:len(seg)] = seg
                seg = pad
                self._pdp[name] = -1
            else:
                self._pdp[name] = p + frames
            g = {'kick': 0.70, 'snare': 0.55, 'hat': 0.12, 'openhat': 0.15}[name] * self._pdv[name]
            acc += seg.astype(np.float64) * g
        np.clip(acc, -0.98, 0.98, out=acc)
        return acc.astype(np.float32)

    def _music_slice(self, frames):
        """按播放头取一段；搓碟时按手的速度前后回读（支持倒放）。"""
        total = len(self.music)
        pos = self._music_pos
        rate = self.scratch_rate if time.monotonic() < self._scratch_until else 1.0
        if abs(rate) < 0.08:
            rate = 1.0                       # 手停住就恢复原速，避免卡在静音处像“没声音”
        if abs(rate - 1.0) < 1e-3:
            start = int(pos)
            if start + frames <= total:
                seg = self.music[start:start + frames]
            else:
                cut = total - start
                seg = np.concatenate((self.music[start:], self.music[:frames - cut]))
            self._music_pos = (start + frames) % total
            return seg
        idx = np.mod(pos + rate * np.arange(frames), total)
        i0 = idx.astype(np.int64)
        frac = (idx - i0).astype(np.float32)
        i1 = (i0 + 1) % total
        seg = self.music[i0] * (1.0 - frac) + self.music[i1] * frac
        self._music_pos = float(np.mod(pos + rate * frames, total))
        return seg.astype(np.float32)

    def _detect_kick(self, seg):
        """原曲低频 onset 检测：给出真实底鼓时刻，让 VJ 和 TECHNO 鼓点同步。"""
        mono = seg.mean(axis=1) if getattr(seg, 'ndim', 1) > 1 else seg
        mono = mono.astype(np.float32)
        k = 24   # 48k/24 ≈ 2kHz 的滑动平均，近似低通，突出底鼓
        low = np.convolve(mono, np.ones(k, dtype=np.float32) / k, mode='same')
        rms = float(np.sqrt(np.mean(low * low)) + 1e-9)
        env = getattr(self, '_k_env', rms)
        self._k_env = 0.92 * env + 0.08 * rms
        self._low_rms = rms
        now = time.monotonic()
        if rms > self._k_env * 1.55 and rms > 0.012 and now - self._kick_t > 0.16:
            self._kick_t = now
        if rms > self._k_env * 1.30 and rms > 0.010 and now - self._snare_t > 0.20:
            self._snare_t = now

    def music_progress(self):
        """返回 (已播放秒数, 总秒数)；没有音轨时返回 (0, 0)。"""
        data = self.music
        if data is None:
            return 0.0, 0.0
        return float(self._music_pos) / SAMPLE_RATE, len(data) / SAMPLE_RATE

    def seek_music(self, frac):
        """按比例跳转播放头（0..1）。"""
        data = self.music
        if data is None:
            return
        with self._lock:
            self._music_pos = int(max(0.0, min(1.0, frac)) * len(data))
        self._echo_buf.fill(0.0)
        self._echo_pos = 0

    def set_scene(self, index):
        """-1 = 自动轮换，否则固定到某个场景。"""
        with self._lock:
            self.auto = index < 0
            if index >= 0:
                self.scene_index = index % len(SCENES)

    def scene(self):
        return SCENES[self.scene_index]

    def chord_table(self):
        table = self.scene()['chords']
        if self.minor and table is MAJOR:
            return MINOR
        return table

    def status(self):
        """(手势, 场景 · 和弦, 是否有手)"""
        return (GESTURES.get(self.gesture, '其他'),
                f"{self.scene()['name']} · {self.chord_table()[self._index % 4][0]}",
                self.present)

    def snapshot(self):
        with self._lock:
            return list(self.levels)

    def active(self):
        return [NAMES[i] for i, level in enumerate(self.snapshot()) if level > 0.12]

    # ---- audio thread ----------------------------------------------------
    def _trigger(self, voice, freq, kind):
        chosen = self.sets[kind].pick(freq)
        if chosen is None:
            return
        hz, data = chosen
        voice.update(ptr=0.0, ratio=freq / hz, data=data, active=True, atk=SAMPLE_ATK)

    def _read(self, voice, frames):
        """从采样里按固定比例线性插值取一块，尾部 50 ms 淡出避免爆音。"""
        data = voice['data']
        if data is None or not voice['active']:
            return None
        pos = voice['ptr'] + voice['ratio'] * np.arange(frames)
        if pos[0] >= len(data) - 2:
            voice['active'] = False
            return None
        i0 = np.minimum(pos.astype(np.int64), len(data) - 2)
        frac = pos - i0
        block = data[i0] * (1.0 - frac) + data[i0 + 1] * frac
        atk = voice.get('atk', 0)
        if atk > 0:
            ramp = np.clip((SAMPLE_ATK - atk + np.arange(frames)) / SAMPLE_ATK, 0.0, 1.0)
            block = block * ramp
            voice['atk'] = max(0, atk - frames)
        block *= np.clip((len(data) - 2 - pos) / 2400.0, 0.0, 1.0)
        voice['ptr'] += voice['ratio'] * frames
        if voice['ptr'] >= len(data) - 2:
            voice['active'] = False
        return block

    def _emo_notes(self, g, t0, val):
        pr = EMO_GENRE.get(g, EMO_GENRE[0])
        chords = pr['chs'] or (MAJOR if val > 0.66 else (MINOR if val > 0.33 else DARK))
        return chords[int(t0 / 6.0) % len(chords)][1], pr

    def _emo_voice(self, g, tt, notes, aro, frames):
        """单一声部：g=0/1 氛围垫，2/3/4/5 各自成曲。"""
        fs = SAMPLE_RATE
        n = np.arange(frames, dtype=np.float64) / fs
        tau = 2.0 * np.pi
        pr = EMO_GENRE.get(g, EMO_GENRE[0])
        left = np.zeros(frames); right = np.zeros(frames)
        if g in (2, 3, 4, 5):
            bpm = {2: 90.0, 3: 86.0, 4: 138.0, 5: 76.0}[g]
            beat = tt * (bpm / 60.0)
            frac = beat - np.floor(beat)
            bidx = np.floor(beat).astype(np.int64) % 4
            nzw = np.random.uniform(-1.0, 1.0, frames)
            nz = np.convolve(nzw, np.ones(11, dtype=np.float64) / 11.0, mode='same')
            r0 = float(notes[0]); r1 = float(notes[1]); r2 = float(notes[2]); r3 = float(notes[3])
            if g == 2:
                chug = np.exp(-frac * 11.0)
                e8 = np.exp(-frac * 24.0)
                gtr = (np.sin(tau * r0 * tt) + 0.55 * np.sin(tau * r0 * 1.5 * tt)
                       + 0.30 * np.sin(tau * r0 * 2.0 * tt)) * 0.075 * (0.75 * chug + 0.35 * e8)
                bass = np.sin(tau * r0 * 0.5 * tt) * 0.100 * chug
                kick = np.sin(tau * 52.0 * tt) * np.exp(-frac * 14.0) * 0.100
                sna = np.where(bidx == 2, np.exp(-frac * 18.0), 0.0) * nz * 0.085
                hat = nz * np.exp(-frac * 45.0) * 0.018
                left += gtr + bass + kick + sna + hat
                right += gtr * 0.96 + bass + kick + sna * 0.9 + hat * 1.1
            elif g == 3:
                sub = np.sin(tau * r0 * 0.5 * tt) * np.exp(-frac * 4.0) * 0.125
                kick = np.sin(tau * 48.0 * tt) * np.exp(-frac * 16.0) * 0.095
                sna = np.where((bidx == 1) | (bidx == 3), np.exp(-frac * 22.0), 0.0) * (nz * 0.075 + np.sin(tau * 190.0 * tt) * 0.035)
                hat = nz * np.exp(-((beat * 2.0) % 1.0) * 45.0) * 0.025
                stab = np.where((bidx == 0) | (bidx == 2), np.exp(-frac * 9.0), 0.0) * 0.035
                chd = (np.sin(tau * r1 * tt) + 0.6 * np.sin(tau * r2 * tt)) * stab
                left += sub + kick + sna + hat + chd
                right += sub + kick + sna * 0.95 + hat * 1.05 + chd * 1.02
            elif g == 4:
                swb = tt * (bpm / 60.0) * 2.0
                sfrac = swb - np.floor(swb)
                ride = nz * np.exp(-sfrac * 38.0) * 0.030 + np.sin(tau * 5200.0 * tt) * np.exp(-sfrac * 50.0) * 0.008
                q = np.floor(beat).astype(np.int64)
                walk = np.choose(q % 4, [r0 * 0.5, r1 * 0.5, r2 * 0.5, r3 * 0.5])
                bass = np.sin(tau * walk * tt) * 0.100 * np.exp(-frac * 5.0)
                comp = np.exp(-((beat * 1.5) % 1.0) * 12.0) * 0.045
                chd = (np.sin(tau * r1 * 2.0 * tt) + 0.7 * np.sin(tau * r2 * 2.0 * tt)
                       + 0.45 * np.sin(tau * r3 * 2.0 * tt)) * comp
                left += bass + ride + chd * 0.95
                right += bass + ride * 1.08 + chd
            else:
                ar = tt * 5.0
                afrac = ar - np.floor(ar)
                aidx = np.floor(ar).astype(np.int64) % 4
                af = np.choose(aidx, [r0 * 2.0, r1 * 2.0, r2 * 2.0, r3 * 2.0])
                arp = np.sin(tau * af * tt) * np.exp(-afrac * 3.2) * 0.065
                pad = (np.sin(tau * r0 * tt) + 0.5 * np.sin(tau * r1 * tt)
                       + 0.4 * np.sin(tau * r2 * tt)) * 0.024
                left += arp * 0.85 + pad
                right += arp + pad * 1.02
            return left, right
        # ---- 0 / 1：环境氛围 ----
        for i, f in enumerate(notes):
            ph = self._emo_phase[i]
            sig = (np.sin(tau * f * n + ph) + 0.30 * np.sin(2.0 * (tau * f * n + ph))
                   + 0.14 * np.sin(3.0 * (tau * f * n + ph))
                   + 0.07 * np.sin(5.0 * (tau * f * n + ph)))
            self._emo_phase[i] = (ph + tau * f * frames / fs) % tau
            amp = (0.026 + 0.016 * aro) * pr['pad'] * (1.0 - 0.16 * i)
            left += amp * sig * (1.0 - 0.22 * i)
            right += amp * sig * (0.62 + 0.13 * i)
        f0 = notes[0] * 0.5
        ph = self._emo_bass_phase
        bass = np.sin(tau * f0 * n + ph) * (pr['bass'] * (1.0 - 0.55 * aro))
        self._emo_bass_phase = (ph + tau * f0 * frames / fs) % tau
        left += bass; right += bass
        self._emo_bell_t += frames / fs
        if self._emo_bell_t >= self._emo_period:
            self._emo_bell_t = 0.0
            self._emo_period = max(0.6, pr['bell'] - 1.4 * aro)
            self._emo_tick = (self._emo_tick + 1) % 4
            self._emo_bell_f = float(notes[(self._emo_tick + 1) % 4]) * 2.0
            self._emo_bell_pos = 0.0
        if self._emo_bell_f > 0.0 and self._emo_bell_pos < 6.0:
            t = self._emo_bell_pos + n
            bell = np.sin(tau * self._emo_bell_f * t) * (0.045 + 0.035 * aro) * np.exp(-t / pr['decay'])
            left += bell * 0.82; right += bell
            self._emo_bell_pos += frames / fs
        return left, right

    def _load_loops(self):
        """FREE PLAY 分轨：同一段 9 秒素材拆出的 kick/perc/bass/oud/ney，天然对拍。"""
        self._loops = {}
        self._loop_gains = {}
        self._loop_pos = 0
        base = os.path.join(MUSIC_DIR, 'loops')
        for key in ('kick', 'perc', 'bass', 'oud', 'ney'):
            path = os.path.join(base, 's_%s.wav' % key)
            if not os.path.exists(path):
                continue
            try:
                data = load_wav(path)
            except Exception:
                continue
            if len(data) < SAMPLE_RATE:
                continue
            peak = float(np.max(np.abs(data))) or 1.0
            self._loops[key] = (data / peak).astype(np.float32)
            self._loop_gains[key] = 0.0

    def _loop_mix(self, frames):
        """按当前手势叠分轨；增益逐块平滑，切层不会有咔哒声。"""
        if getattr(self, '_loops', None) is None:
            self._load_loops()
        if not self._loops:
            return None
        g = int(getattr(self, 'genre', 0))
        ar = max(0.0, min(1.0, float(getattr(self, 'arousal', 0.3))))
        if g == 1:
            tgt = {'kick': 0.85, 'bass': 1.00}
        elif g == 2:
            tgt = {'kick': 1.00, 'perc': 0.90}
        elif g == 3:
            tgt = {'kick': 0.95, 'perc': 0.80, 'bass': 0.90}
        elif g == 4:
            tgt = {'kick': 0.85, 'perc': 0.70, 'oud': 0.95}
        elif g == 5:
            tgt = {'kick': 0.90, 'perc': 0.75, 'bass': 0.70, 'oud': 0.85, 'ney': 0.60}
        else:
            tgt = {'kick': 0.95, 'perc': 0.55, 'bass': 0.75}
        # 动作越大，旋律/色彩层越出来；安静时只留节奏骨架
        tgt['oud'] = tgt.get('oud', 0.0) * (0.45 + 0.75 * ar)
        tgt['ney'] = tgt.get('ney', 0.0) * (0.30 + 0.90 * ar)
        if ar > 0.60:
            tgt['perc'] = min(1.0, tgt.get('perc', 0.0) + 0.15)

        idx = self._loop_pos + np.arange(frames, dtype=np.int64)
        out = np.zeros(frames, dtype=np.float32)
        for key, buf in self._loops.items():
            cur = self._loop_gains.get(key, 0.0)
            cur += (tgt.get(key, 0.0) - cur) * 0.05
            self._loop_gains[key] = cur
            if cur < 0.003:
                continue
            out += buf[idx % len(buf)] * cur
        self._loop_pos = int((self._loop_pos + frames) % 1000000000)
        return out * 0.36

    def _emotion_block(self, frames, t0):
        """FREE PLAY：9 秒分轨现场叠层，手势决定叠哪几层（不整首播放、不随机切碎）。"""
        loop = self._loop_mix(frames)
        if loop is None:
            # 分轨缺失时兜底用氛围垫，至少不是静音
            val = max(0.0, min(1.0, self.val))
            aro = max(0.0, min(1.0, self.arousal))
            notes, _pr = self._emo_notes(0, t0, val)
            left, right = self._emo_voice(0, t0 + np.arange(frames) / SAMPLE_RATE, notes, aro, frames)
            gv = self._emo_gain(0)
            left = left * gv; right = right * gv
        else:
            left = loop.copy(); right = loop.copy()
        self._emo_level += 0.012 * ((0.90 if loop is not None else 0.70) - self._emo_level)
        # 动作特征：捏合压暗（低通），上下滑提亮/压暗（高频增益）
        _pin = float(getattr(self, 'pinch', 0.0)); _sl = float(getattr(self, 'slide', 0.0))
        if _pin > 0.02 or abs(_sl) > 0.02:
            _ker = np.ones(8, dtype=np.float32) / 8.0
            _lpL = np.convolve(left.astype(np.float32), _ker, mode='same')
            _lpR = np.convolve(right.astype(np.float32), _ker, mode='same')
            _hpL = left - _lpL; _hpR = right - _lpR
            left = left * (1.0 - 0.70 * _pin) + _lpL * (0.70 * _pin)
            right = right * (1.0 - 0.70 * _pin) + _lpR * (0.70 * _pin)
            if abs(_sl) > 0.02:
                left = left + _sl * 0.55 * _hpL; right = right + _sl * 0.55 * _hpR
        left *= self._emo_level; right *= self._emo_level
        # 软限幅代替硬削波：整体抬高响度，峰值只被压弯不会被切方
        return (0.96 * np.tanh(left * 2.4)).astype(np.float32), (0.96 * np.tanh(right * 2.4)).astype(np.float32)

    def _emo_gain(self, g):
        """每种曲风的响度补偿，切换时不会忽大忽小。"""
        return {0:1.00, 1:1.06, 2:1.60, 3:1.36, 4:1.30, 5:1.24}.get(int(g), 1.0)

    def _callback(self, outdata, frames, time_info, status):
        with self._lock:
            levels = list(self.levels)
            index, auto, scene_index = self._index, self.auto, self.scene_index
        scene = SCENES[scene_index]
        n = np.arange(1, frames + 1, dtype=np.float64)
        self._t += frames / SAMPLE_RATE
        if self.emotion_on:
            emo_l, emo_r = self._emotion_block(frames, self._t)
            # 氛围层同样过手势效果链：滤波 / 手指 / 四角 / 混响 / 延迟都要生效
            perf = self._perf_block(frames) if self.perf_enabled else np.zeros(frames, dtype=np.float32)
            mono = ((emo_l + emo_r) * 0.5 + perf).astype(np.float32)
            fx_l, fx_r = self._fx_process(mono)
            outdata[:, 0] = fx_l.astype(np.float32)
            outdata[:, 1] = fx_r.astype(np.float32)
            return

        # 场景自动轮换 + 和弦推进
        self._clock += frames
        self._scene_clock += frames
        if self._clock >= scene['chord_seconds'] * SAMPLE_RATE:
            self._clock -= scene['chord_seconds'] * SAMPLE_RATE
            index = self._index = (index + 1) % 4
        if auto and self._scene_clock >= SCENE_SECONDS * SAMPLE_RATE:
            self._scene_clock -= SCENE_SECONDS * SAMPLE_RATE
            with self._lock:
                self.scene_index = (self.scene_index + 1) % len(SCENES)
            self._index = index = 0

        chord = scene['chords'][index % 4][1]
        pad = scene['pad']
        pad_norm = sum(pad)
        bright = 0.75 + 0.35 * self.openness
        pad_l = np.zeros(frames)
        pad_r = np.zeros(frames)
        for i in range(4):
            target = chord[i] * (1.0 + 0.04 * self.openness)
            self._pad_freq[i] += 0.06 * (target - self._pad_freq[i])
            f = self._pad_freq[i]
            w = 2.0 * math.pi * f / SAMPLE_RATE
            ph = self._pad_phase[i] + w * n
            self._pad_phase[i] = ph[-1] % (2.0 * math.pi)
            wave = np.zeros(frames)
            for k, gain in enumerate(pad, start=1):
                wave += gain * np.sin(k * ph)
            wave /= pad_norm
            if scene['detune']:
                w2 = 2.0 * math.pi * (f + scene['detune']) / SAMPLE_RATE
                ph2 = self._pad_dphase[i] + w2 * n
                self._pad_dphase[i] = ph2[-1] % (2.0 * math.pi)
                wave += 0.55 * np.sin(ph2) / pad_norm
            lfo = (0.85 + 0.15 * math.sin(2.0 * math.pi * 0.07 * self._t + i * 1.3)) * bright
            pad_l += scene['pad_gain'] * lfo * wave * (1.0 - 0.10 * i)
            pad_r += scene['pad_gain'] * lfo * wave * (0.70 + 0.10 * i)

        # 超低音 drone（暗潮场景）：根音低八度 + 微失谐拍频，幽灵感来源
        if scene.get('drone'):
            f0 = self._pad_freq[0] * 0.5
            w = 2.0 * math.pi * f0 / SAMPLE_RATE
            ph = self._drone_phase + w * n
            self._drone_phase = ph[-1] % (2.0 * math.pi)
            wob = 0.7 + 0.3 * math.sin(2.0 * math.pi * 0.13 * self._t)
            dgain = scene['drone'] * wob * (0.7 + 0.6 * self.openness)
            drone = dgain * (np.sin(ph) + 0.18 * np.sin(2.0 * ph))  # 加八度泛音而不是拍频，更干净
            pad_l += drone
            pad_r += drone

        # 自动琶音已移除：只保留手势触发的旋律，不弹就安静
        kind = scene.get('sampler')
        source = self.sets.get(kind) if kind else None
        sampler = bool(source and source.items)
        pan = clamp(self.pan)
        arp_l = np.zeros(frames)
        arp_r = np.zeros(frames)

        # 四指旋律：每根手指在立体声里各占一个位置
        mel_l = np.zeros(frames)
        mel_r = np.zeros(frames)
        if sampler:
            # 只在鼓机步进边界触发新音符（对齐节拍）；鼓机关闭时立即触发
            can_trig = self._step_fired or not (self.drums_enabled and self._drum)
            self._step_fired = False
            for i in range(4):
                voice, target = self._mel[i], levels[i]
                if can_trig and target > 0.12 and (not voice['active'] or target - voice['level'] > 0.30):
                    self._trigger(voice, chord[i], kind)
                voice['level'] = target
                if voice['active']:
                    block = self._read(voice, frames)
                    if block is not None:
                        gain = 0.18 + 0.36 * target
                        mel_l += block * gain * (1.0 - 0.42 * i / 3.0)
                        mel_r += block * gain * (0.58 + 0.42 * i / 3.0)
        else:
            for i in range(4):
                target, start = levels[i], self._env[i]
                tau = ATTACK if target >= start else RELEASE
                beta = math.exp(-1.0 / (SAMPLE_RATE * tau))
                env = target + (start - target) * beta ** n
                self._env[i] = env[-1]
                if target <= 0.0 and env[-1] < 1e-4:
                    self._phase[i] = 0.0
                    continue
                w = 2.0 * math.pi * chord[i] / SAMPLE_RATE
                ph = self._phase[i] + w * n
                self._phase[i] = ph[-1] % (2.0 * math.pi)
                voice = MEL_W * env * (np.sin(ph) + 0.22 * np.sin(2.0 * ph) + 0.08 * np.sin(3.0 * ph))
                mel_l += voice * (1.0 - 0.42 * i / 3.0)
                mel_r += voice * (0.58 + 0.42 * i / 3.0)

        # 短多抽头延迟，给声音一点空间感
        buf, pos = self._delay, self._pos

        def taps(side_offset):
            total = np.zeros(frames)
            for delay, weight in DELAY_TAPS:
                idx = (pos + frames - int((delay + side_offset) * SAMPLE_RATE)
                       + np.arange(frames)) % DELAY_SIZE
                total += weight * np.take(buf, idx, mode='wrap')
            return total

        left = pad_l + arp_l + mel_l
        right = pad_r + arp_r + mel_r

        # ---- 鼓机：稳定节拍，手的张开度调节踩镲密度 ----
        drum_l = np.zeros(frames)
        drum_r = np.zeros(frames)
        if self.drums_enabled and self._drum:
            steps_per_sec = self.bpm / 15.0        # 16 分音符
            self._drum_accum += frames
            step_frames = SAMPLE_RATE / steps_per_sec
            import random
            while self._drum_accum >= step_frames:
                self._drum_accum -= step_frames
                step = self._drum_step % 16
                if step == 0 and self._drum_step > 0:
                    self._drum_bar += 1
                bar = self._drum_bar % 4
                swing = int(step_frames * 0.22)  # 奇数 16 分延迟（swing 感）
                # Keep the groove predictable; subtle alternating hat velocity adds feel.
                hum = lambda v: v
                md = self.midi_drums

                def _hit(name, v, delay=0):
                    v = hum(v)
                    if md is not None:
                        md(name, v)           # MIDI 鼓 → Ableton Drum Rack
                    else:
                        self._drum_ptr[name] = -delay if delay else 0
                        self._drum_vel[name] = v

                # 底鼓：主干 1、9 步 + 11 步切分；第 4 小节 15 步加个推进
                if step in (0, 8):
                    _hit('kick', 1.0)
                    self._kick_t = time.monotonic()
                elif step == 10 and bar in (1, 3):
                    _hit('kick', 0.62)
                    self._kick_t = time.monotonic()
                # 军鼓：4、12 backbeat；第 4 小节 15 步 ghost note 加花
                if step in (4, 12):
                    _hit('snare', 1.0)
                    self._snare_t = time.monotonic()
                elif step == 15 and bar == 3:
                    _hit('snare', 0.35)
                # 闭镲：8 分音符，正拍重、反拍轻；张开度大时 16 分铺满；奇数步 swing
                if step % 2 == 0:
                    _hit('hat', 1.0 if step % 4 == 0 else 0.55)
                elif self.openness > 0.55:
                    _hit('hat', 0.4, delay=swing)
                # 开镲：第 2、4 小节的 15 步
                if step == 14 and bar in (1, 3):
                    _hit('openhat', 0.55)
                self._drum_step += 1
                self._step_fired = True
            for name in ('kick', 'snare', 'hat', 'openhat'):
                data = self._drum.get(name)
                ptr = self._drum_ptr[name]
                if data is None:
                    continue
                if ptr < 0:  # swing 延迟中：先补静音再开始
                    skip = -ptr
                    if skip >= frames:
                        self._drum_ptr[name] = ptr + frames
                        continue
                    seg = np.zeros(frames)
                    n2 = min(frames - skip, len(data))
                    seg[skip:skip + n2] = data[:n2]
                    self._drum_ptr[name] = n2 if n2 < len(data) else -1
                else:
                    avail = len(data) - ptr
                    if avail <= 0:
                        self._drum_ptr[name] = -1
                        continue
                    if avail >= frames:
                        seg = data[ptr:ptr + frames]
                        self._drum_ptr[name] = ptr + frames
                    else:
                        seg = np.zeros(frames)
                        seg[:avail] = data[ptr:]
                        self._drum_ptr[name] = -1
                g = 0.9 if name == 'kick' else 0.5 if name == 'snare' else 0.11 if name == 'hat' else 0.13
                g *= self._drum_vel[name]
                drum_l += seg * g
                drum_r += seg * g

        left += taps(0.0)
        right += taps(0.009)
        # 预览音 + 持续音（伴奏/手势）：单独一路，不受旋律层音量门控影响
        pv = None
        if self._pv or self._voices:
            pv = self._pv_block(frames) if self._pv else np.zeros(frames, dtype=np.float32)
            if self._voices:
                pv = pv + self._voice_block(frames)
        mono = 0.5 * (left + right)
        end = pos + frames
        if end <= DELAY_SIZE:
            buf[pos:end] = mono
        else:
            cut = DELAY_SIZE - pos
            buf[pos:] = mono[:cut]
            buf[:end - DELAY_SIZE] = mono[cut:]
        self._pos = end % DELAY_SIZE

        # 旋律层受 enabled 控制（MIDI 开启时静音），鼓机始终独立播放
        self._master += 0.25 * ((1.0 if self.enabled else 0.0) - self._master)
        mel_scale = self._master * self.gain * 1.2
        # 演奏层只在“自由模式”（SYNTH / EMOTION）叠加；
        # PLAY TRACK 模式只处理原曲，不额外发声
        perf = np.zeros(frames, dtype=np.float32)
        if self.perf_enabled and not self.music_on:
            perf = self._perf_block(frames)
        if self.music is not None and self.music_on:
            # Remix 模式：只把原曲过手势效果链；不做 tanh，避免压扁鼓的瞬态
            seg = self._music_slice(frames)
            self._detect_kick(seg)   # 用真实低频给 VJ 打拍
            left, right = self._fx_process(seg)
            if pv is not None:
                left = left + pv
                right = right + pv
            outdata[:, 0] = self._limit(left).astype(np.float32)
            outdata[:, 1] = self._limit(right).astype(np.float32)
            return
        left = left * mel_scale + drum_l * self.gain * 1.2 + perf
        right = right * mel_scale + drum_r * self.gain * 1.2 + perf
        # 预览音最后叠加，保证任何模式下都听得见
        if pv is not None:
            left = left + pv
            right = right + pv

        if self.genre or self._ga > 0.03:
            # 风格手势激活：合成器同样过手势效果链（先软饱和防爆）
            mono = np.tanh((left + right) * 0.45).astype(np.float32)
            fx_l, fx_r = self._fx_process(mono, vol_scale=1.0)
            outdata[:, 0] = self._limit(fx_l).astype(np.float32)
            outdata[:, 1] = self._limit(fx_r).astype(np.float32)
            return

        left = self._limit(left)
        right = self._limit(right)
        outdata[:, 0] = left.astype(np.float32)
        outdata[:, 1] = right.astype(np.float32)

    def start(self):
        if self._stream is not None:
            return True
        try:
            import sounddevice as sd
        except Exception as exc:
            self.error = '音频库不可用：' + str(exc)
            return False
        try:
            stream = sd.OutputStream(samplerate=SAMPLE_RATE, blocksize=BLOCK, channels=2,
                                     dtype='float32', callback=self._callback, device=self.output_device)
            stream.start()
        except Exception as exc:
            self.error = '音频输出打不开：' + str(exc)
            return False
        self._sd, self._stream, self.error = sd, stream, ''
        return True

    def stop(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
