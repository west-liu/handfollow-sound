import sounddevice as sd
for dev in [6, 7, 9, 8, 5]:
    try:
        s = sd.OutputStream(samplerate=48000, blocksize=512, channels=2,
                           dtype='float32', device=dev)
        s.start(); s.stop(); s.close()
        print(dev, 'OK 2ch 48k')
    except Exception as e:
        print(dev, 'FAIL', type(e).__name__, str(e)[:80])
