import time
import numpy as np
import sounddevice as sd

jobs = [
    (6,  'MME UMC OUT 1-4'),
    (7,  'MME UMC OUT 3-4'),
    (9,  'MME UMC OUT 1-2'),
    (8,  'MME Realtek 笔记本喇叭'),
    (22, 'WASAPI Realtek 笔记本喇叭'),
]
sr = 48000
dur = 1.0
freqs = [523.25, 587.33, 659.25, 698.46, 783.99]

for i, (idx, name) in enumerate(jobs):
    t = np.arange(int(sr * dur)) / sr
    tone = (0.25 * np.sin(2 * np.pi * freqs[i] * t)).astype(np.float32)
    ch = np.column_stack([tone, tone])
    n = len(ch)
    pos = [0]
    def cb(out, frames, *_):
        k = min(frames, n - pos[0])
        out[:k] = ch[pos[0]:pos[0] + k]
        if k < frames:
            out[k:] = 0
        pos[0] += k
    try:
        st = sd.OutputStream(samplerate=sr, channels=2, dtype='float32', device=idx, callback=cb)
        st.start()
        time.sleep(dur + 0.15)
        st.stop(); st.close()
        print(f'[OK] #{i+1} {name} idx={idx}')
    except Exception as e:
        print(f'[FAIL] #{i+1} {name} idx={idx} {type(e).__name__}: {e}')
    time.sleep(0.4)
