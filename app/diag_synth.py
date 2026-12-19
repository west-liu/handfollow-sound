import sys, os, wave, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sounddevice as sd
from audio import Synth, SAMPLE_RATE

print('default device:', sd.default.device)
for i, d in enumerate(sd.query_devices()):
    if d['max_output_channels'] > 0:
        print('out', i, d['name'])

s = Synth()
print('stream_error=', repr(s.error))
print('sampler_error=', repr(s.sampler_error))
ok = s.start()
print('start=', ok, 'stream_error=', repr(s.error))
s.enabled = True
s.gain = 1.0
s.preview_note(76, 110)
s.voice_on(72, 110)
s.update([0.8, 0.7, 0.6, 0.5], pan=0.5)

frames = 512
secs = 2.0
blocks = int(secs * SAMPLE_RATE / frames)
lr = rr = 0.0
out_all = []
for b in range(blocks):
    out = np.zeros((frames, 2), dtype=np.float32)
    s._callback(out, frames, None, None)
    out_all.append(out.copy())
    lr = max(lr, float(np.sqrt(np.mean(out[:, 0] ** 2))))
    rr = max(rr, float(np.sqrt(np.mean(out[:, 1] ** 2))))
print('peak RMS L=%.4f R=%.4f' % (lr, rr))

audio = np.concatenate(out_all, axis=0)
audio = np.clip(audio, -1, 1)
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'diag_out.wav')
with wave.open(path, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SAMPLE_RATE)
    w.writeframes((audio * 32767).astype(np.int16).tobytes())
print('wav ->', path)
