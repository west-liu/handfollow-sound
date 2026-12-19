import os, sys, numpy as np, wave
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio import KICK_PATH, SNARE_PATH, HAT_PATH, load_wav
for name, p in [('kick',KICK_PATH),('snare',SNARE_PATH),('hat',HAT_PATH)]:
    if not os.path.exists(p):
        print(name, 'MISSING', p); continue
    try:
        d = load_wav(p)
        rms = float(np.sqrt(np.mean(d**2)))
        zc = float(np.mean(np.abs(np.diff(np.sign(d)))>0))
        print(f'{name:6} len={len(d):7} peak={np.max(np.abs(d)):.3f} rms={rms:.3f} ZCR={zc:.3f}')
    except Exception as e:
        print(name, 'ERR', e)
