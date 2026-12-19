import sounddevice as sd, numpy as np, wave, os, time
APP = os.path.dirname(__file__)
for dev, name in [(1, 'umc_in12'), (36, 'stereo_mix')]:
    try:
        rec = sd.rec(int(48000 * 6), samplerate=48000, channels=2,
                     dtype='float32', device=dev)
        sd.wait()
        p = float(np.max(np.abs(rec)))
        r = float(np.sqrt(np.mean(rec ** 2)))
        zcr = float(np.mean(np.abs(np.diff(np.sign(rec), axis=0)) > 0)) / 2
        out = os.path.join(APP, f'cap_{name}.wav')
        with wave.open(out, 'wb') as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
            w.writeframes((np.clip(rec, -1, 1) * 32767).astype('<i2').tobytes())
        print(name, 'dev', dev, 'peak=%.3f rms=%.4f zcr=%.3f' % (p, r, zcr), '->', out)
    except Exception as e:
        print(name, 'FAIL', type(e).__name__, str(e)[:90])
