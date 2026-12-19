import os, sys, wave
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audio import Synth, SCENES, BLOCK, SAMPLE_RATE

s = Synth()
s.enabled = True
s.gain = 1.0
s.set_scene(0)
scene = SCENES[0]
print('scene=', scene['name'], 'sampler=', scene.get('sampler'))
s.update([0.85, 0.75, 0.65, 0.55], None, True)

blocks = 240  # 约 2.5 秒
out = []
for b in range(blocks):
    block = np.zeros((BLOCK, 2), dtype=np.float32)
    s._callback(block, BLOCK, None, None)
    out.append(block)
mix = np.vstack(out)
mono = mix.mean(axis=1)

peak = float(np.max(np.abs(mono)))
rms = float(np.sqrt(np.mean(mono**2)))
zc = float(np.mean(np.abs(np.diff(np.sign(mono))) > 0))
# 点击：相邻样本差分峰值
der = np.diff(mono)
click = float(np.max(np.abs(der)))
print(f'peak={peak:.3f} rms={rms:.3f} ZCR={zc:.3f} maxDeriv={click:.3f}')

# 分段看峰值/RMS，找爆音段
seg = SAMPLE_RATE // 2  # 0.5s
for i in range(0, len(mono), seg):
    segx = mono[i:i+seg]
    if len(segx) == 0: continue
    print(f'  t={i/SAMPLE_RATE:4.1f}s peak={np.max(np.abs(segx)):.3f} rms={np.sqrt(np.mean(segx**2)):.3f}')

# 保存 wav 供试听
wav_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'piano_render.wav')
pcm = np.clip(mono, -1, 1)
pcm = (pcm * 32767).astype('<i2')
with wave.open(wav_path, 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE)
    w.writeframes(pcm.tobytes())
print('saved', wav_path)
