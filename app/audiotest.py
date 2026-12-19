import numpy as np, sounddevice as sd, sys, time

sr = 44100
t = np.linspace(0, 0.6, int(sr*0.6), endpoint=False)
tone = (0.3 * np.sin(2*np.pi*440*t)).astype(np.float32)

targets = [int(x) for x in sys.argv[1:]] or [6, 8, 18]
for dev in targets:
    try:
        info = sd.query_devices(dev)
        ch = min(2, info['max_output_channels'])
        audio = np.column_stack([tone, tone])[:, :ch]
        sd.play(audio, sr, device=dev)
        sd.wait()
        print(f"OK dev={dev} {info['name']}")
    except Exception as e:
        print(f"FAIL dev={dev} {type(e).__name__}: {e}")
