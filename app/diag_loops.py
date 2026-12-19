import os, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio import MUSIC_DIR, load_wav
base = os.path.join(MUSIC_DIR, 'loops')
for key in ('kick','perc','bass','oud','ney'):
    p = os.path.join(base, f's_{key}.wav')
    if not os.path.exists(p):
        print(key, 'MISSING'); continue
    d = load_wav(p)
    rms = float(np.sqrt(np.mean(d**2)))
    zc = float(np.mean(np.abs(np.diff(np.sign(d)))>0))
    spec = np.abs(np.fft.rfft(d[:24000]*np.hanning(min(24000,len(d)))))
    fr = np.fft.rfftfreq(min(24000,len(d)), 1/48000)
    print(f'{key:5} len={len(d):7} peak={np.max(np.abs(d)):.3f} rms={rms:.3f} ZCR={zc:.3f} peakF={fr[np.argmax(spec[1:])+1]:.0f}Hz')
