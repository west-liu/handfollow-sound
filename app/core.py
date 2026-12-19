"""Hardware-independent tracking and calibrated transport, shared by UI and tests."""
import math
import random
import time

PINS = [25, 26, 27, 14]
ZERO = [2417] * 4
END = [1667] * 4
SIDES = {'Left': '左手', 'Right': '右手'}
CHAINS = [[0,1,2,3,4], [0,5,6,7,8], [0,9,10,11,12], [0,13,14,15,16], [0,17,18,19,20], [5,9,13,17]]

def clamp(x, lo, hi):
    return min(hi, max(lo, x))

def curl(points, aspect):
    p = [(x*aspect, y) for x,y in points]
    def bend(a,b,c):
        u=(a[0]-b[0],a[1]-b[1]); v=(c[0]-b[0],c[1]-b[1])
        d=math.hypot(*u)*math.hypot(*v)
        return 0 if d<1e-8 else math.pi-math.acos(clamp((u[0]*v[0]+u[1]*v[1])/d,-1,1))
    return (bend(*p[:3])+bend(*p[1:]))/math.pi

def hand(points, side, stamp, aspect=4/3):
    values=[curl(points[i:i+4],aspect) for i in [5,9,13,17]]
    # 大拇指用「指尖到小指根 / 掌宽」判断，比弯曲角稳
    palm=math.hypot(points[5][0]-points[17][0],points[5][1]-points[17][1])
    thumb_ext=palm>1e-6 and math.hypot(points[4][0]-points[17][0],points[4][1]-points[17][1])/palm>1.5
    fingers=int(thumb_ext)+sum(1 for v in values if v<0.5)
    return dict(points=points, side=side, stamp=stamp, aspect=aspect,
                values=values,fingers=fingers,thumb=thumb_ext)

def wire(angles):
    if len(angles)!=4 or not all(math.isfinite(x) for x in angles):
        raise ValueError('目标角度无效')
    return 'SET '+' '.join(f'{clamp(x,0,135)*90/135:.2f}' for x in angles)

def endpoint_config(zero, fist):
    if len(zero)!=4 or len(fist)!=4:
        raise ValueError('需要四指端点')
    cfg=[]
    for z,f in zip(zero,fist):
        z,f=int(z),int(f)
        e=round(z-1.5*(z-f))
        if not(500<=e<z<=2500 and 500<=f<z and 100<=z-e<=1200):
            raise ValueError('端点范围或方向无效')
        cfg.extend([z,e])
    return cfg

class Selector:
    def __init__(self): self.anchor=None
    def select(self, hands, now, choose=random.randrange):
        candidates=[]
        for h in hands:
            if not 0<=now-h['stamp']<=.35: continue
            p=[h['points'][i] for i in [0,5,9,13,17]]
            x=sum(v[0] for v in p)/5; y=sum(v[1] for v in p)/5
            size=max(.04,math.hypot((max(v[0] for v in p)-min(v[0] for v in p))*h['aspect'],max(v[1] for v in p)-min(v[1] for v in p)))
            candidates.append((h,(x,y,size,h['side'],h['stamp'])))
        if not candidates: return None,False
        if self.anchor:
            x,y,size,side,stamp=self.anchor; age=max(0,now-stamp)
            gate=min(.45,max(.12,size*1.6)+min(age,.8)*.15)
            ranked=[]
            for i,(h,a) in enumerate(candidates):
                d=math.hypot((a[0]-x)*h['aspect'],a[1]-y)
                if d<=gate: ranked.append((d+abs(math.log(a[2]/size))*.035+(.04 if a[3]!=side else 0),i))
            if ranked:
                _,i=min(ranked); h,self.anchor=candidates[i]; return h,False
            if age<.8: return None,False
        h,self.anchor=candidates[choose(len(candidates))]
        return h,True

class Motion:
    def __init__(self):
        self.selector=Selector(); self.limit=135; self.bound=False
        self.open=[0]*4; self.closed=[.85]*4
        self.targets=[0.0]*4; self.observed=[0.0]*4
        self.following=False; self.holding=False; self.binding=False
        self.samples=[]; self.bind_side=''; self.progress=0
        self.last_pose=-1e9; self.valid=False; self.count=0
        self.consecutive=0; self.selected=None; self.waiting=False
        self.start_after_bind=False
    def bind(self, start=True):
        self.binding=True; self.samples=[]; self.progress=0; self.bind_side=''
        self.selector.anchor=None; self.consecutive=0; self.start_after_bind=start
    def miss(self):
        self.valid=False; self.consecutive=0; self.selected=None
        self.samples=[]; self.progress=0
        self.waiting=self.following
    def accept(self, hands, now):
        self.count=len(hands)
        h,changed=self.selector.select(hands,now)
        if not h or not all(math.isfinite(v) for v in h['values']):
            self.miss(); return False
        if changed or now-self.last_pose>.35:
            self.consecutive=0; self.samples=[]; self.progress=0
        self.selected=h; self.last_pose=h['stamp']; self.consecutive+=1
        self.valid=self.consecutive>=2
        values=h['values']
        self.observed=[]
        for v,o,c in zip(values,self.open,self.closed):
            t=clamp((v-o)/(c-o),0,1) if c-o>.15 else 0
            t=0 if t<.06 else 1 if t>.94 else t
            self.observed.append(t*self.limit)
        if self.binding:
            if max(values)>=.32:
                self.samples=[]; self.progress=0; return False
            if h['side']!=self.bind_side:
                self.samples=[]; self.bind_side=h['side']
            if self.samples and any(abs(a-b)>.08 for a,b in zip(self.samples[-1],values)):
                self.samples=[]
            self.samples.append(values[:]); self.progress=min(1,len(self.samples)/30)
            if len(self.samples)>=30:
                self.open=[sum(row[i] for row in self.samples)/len(self.samples) for i in range(4)]
                self.closed=[v+.85 for v in self.open]; self.observed=[0]*4
                self.bound=True; self.binding=False; return True
        return False
    def start(self):
        if not self.bound: raise ValueError('请先张开手掌绑定')
        self.following=True; self.holding=False; self.binding=False
    def pause(self):
        self.following=False; self.holding=True; self.waiting=False; self.binding=False
    def stop(self):
        self.following=False; self.holding=False; self.waiting=False; self.binding=False
        self.start_after_bind=False
    def tick(self, now):
        if self.following:
            self.waiting=not self.valid or now-self.last_pose>.35
            if not self.waiting:
                self.targets=[clamp(v,0,self.limit) for v in self.observed]
        return self.targets[:] if self.following or self.holding else None
    def record_closed(self, now):
        if self.following or not self.bound or not self.valid or now-self.last_pose>.35:
            raise ValueError('先暂停，握拳保持在画面内再记录')
        values=self.selected['values']
        if any(v-o<=.15 for v,o in zip(values,self.open)):
            raise ValueError('握拳与张开差异不足，请调整手掌朝向')
        self.closed=values[:]
