import sys, time, numpy as np, sounddevice as sd

idx = int(sys.argv[1])
dur = 1.0
sr = 48000
t = np.arange(int(sr*dur))/sr
freq = 523.25 if len(sys.argv) < 3 else float(sys.argv[2])
tone = (0.25*np.sin(2*np.pi*freq*t)).astype(np.float32)
ch = np.column_stack([tone, tone])
n = len(ch)
pos = [0]

def cb(out, frames, *_):
    k = min(frames, n-pos[0])
    out[:k] = ch[pos[0]:pos[0]+k]
    if k < frames: out[k:] = 0
    pos[0] += k

try:
    st = sd.OutputStream(samplerate=sr, channels=2, dtype='float32', device=idx, callback=cb)
    st.start()
    time.sleep(dur+0.2)
    st.stop(); st.close()
    print(f'OK dev={idx} {sd.query_devices(idx)["name"]}')
except Exception as e:
    print(f'FAIL dev={idx} {type(e).__name__}: {e}')
