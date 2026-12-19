import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from audio import Synth, SCENES, BLOCK

s = Synth()
s.enabled = True
s.set_scene(0)
sc = SCENES[0]
print('scene0 =', sc['name'], '| sampler =', sc.get('sampler'), '| pad =', sc.get('pad'), '| pad_gain =', sc.get('pad_gain'))
src = s.sets.get(sc.get('sampler'))
print('set items =', len(src.items) if src else 'NONE', '| error =', src.error if src else '')
if src:
    for hz, d in src.items:
        print('  sample hz=%.1f len=%d peak=%.3f' % (hz, len(d), np.max(np.abs(d))))

# 模拟抬手：四指都勾住
s.update([0.8, 0.7, 0.6, 0.5], None, True)
# 触发旋律
chord = s.chord_table()[0][1]
for i, v in enumerate(s._mel):
    if v is None:
        continue
    s._trigger(v, chord[i], sc.get('sampler'))
# 渲染几帧
out = np.zeros((BLOCK, 2))
for _ in range(6):
    block = np.zeros((BLOCK, 2))
    s._callback(block, BLOCK, None, None)
    out = np.vstack([out, block])
peak = np.max(np.abs(out)); rms = np.sqrt(np.mean(out**2))
print('render peak=%.3f rms=%.3f' % (peak, rms))
active = [v for v in s._mel if v is not None and v['active'] and v['data'] is not None]
print('active sampled voices =', len(active))
