import os, sys, numpy as np, wave
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
d = r'D:\ProgramData\Ableton\Live 12 Suite\Resources\Core Library\Samples\Multisamples\Grand Piano'
for f in sorted(os.listdir(d)):
    if not f.lower().endswith('.aif'):
        continue
    p = os.path.join(d, f)
    raw = open(p, 'rb').read(200)
    # parse COMM size/fields
    pos = 12
    bits = None; frames = None; channels = None; rate = None
    q = raw
    while pos + 8 <= len(q):
        cid = q[pos:pos+4]; size = int.from_bytes(q[pos+4:pos+8], 'big')
        body = q[pos+8:pos+8+size]
        if cid == b'COMM':
            channels = int.from_bytes(body[0:2],'big'); frames=int.from_bytes(body[2:6],'big'); bits=int.from_bytes(body[6:8],'big')
        pos += 8 + size + (size&1)
    from audio import load_aiff
    data = load_aiff(p)
    zc = np.mean(np.abs(np.diff(np.sign(data)))>0)
    # 主频：前 0.5s 峰值频谱
    seg = data[:24000]
    spec = np.abs(np.fft.rfft(seg*np.hanning(len(seg))))
    fr = np.fft.rfftfreq(len(seg), 1/48000)
    peakf = fr[np.argmax(spec[1:])+1]
    print(f'{f:28} bits={bits} frames={frames} ch={channels} len={len(data)} peak={np.max(np.abs(data)):.3f} ZCR={zc:.3f} peakF={peakf:.1f}Hz')
