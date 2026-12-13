"""Offline/shadow incremental learner. Never publishes a model on its own.
Separate acceptance and completion heads, shared feature contract. Positive weights
on a simplex. One version change limited to +/-10% relative to deployed profile.
"""
import math
from .engine import BASE, mix_normalize, unit

def sigmoid(z): return 1/(1+math.exp(-max(-40,min(40,z))))

def project(v,lo,hi):
    # Euclidean projection onto box intersect simplex via bisection.
    if sum(lo)>1+1e-10 or sum(hi)<1-1e-10: raise ValueError('infeasible bounds')
    a=min(x-h for x,h in zip(v,hi))-1; b=max(x-l for x,l in zip(v,lo))+1
    for _ in range(45):
        t=(a+b)/2
        s=sum(min(h,max(l,x-t)) for x,l,h in zip(v,lo,hi))
        if s>1:a=t
        else:b=t
    return [min(h,max(l,x-(a+b)/2)) for x,l,h in zip(v,lo,hi)]

class Head:
    def __init__(self,profiles=BASE,lr=.01,anchor=.02):
        self.w=[list(p) for p in profiles]; self.initial=[list(p) for p in profiles]
        self.bias=0.; self.lr=lr; self.anchor=anchor; self.n=0; self.seen=set()
    def predict(self,x,mix):
        a=mix_normalize(mix)
        return sigmoid(self.bias+8*(sum(a[j]*sum(v*w for v,w in zip(x,self.w[j])) for j in range(3))-.5))
    def update(self,event_id,x,mix,y):
        if event_id in self.seen:return False
        if len(x)!=25 or y not in (0,1):raise ValueError('bad observation')
        x=list(map(unit,x)); a=mix_normalize(mix); err=y-self.predict(x,a)
        for j in range(3):
            v=[w+self.lr*(err*8*a[j]*(f-.5)-self.anchor*(w-b)) for w,b,f in zip(self.w[j],self.initial[j],x)]
            self.w[j]=project(v,[.005]*25,[.15]*25)
        self.bias=max(-8,min(8,self.bias+self.lr*err));self.n+=1;self.seen.add(event_id);return True

class Learner:
    def __init__(self,profiles=BASE):
        self.deployed=[list(p) for p in profiles];self.acceptance=Head(profiles);self.completion=Head(profiles)
    def observe(self,event_id,x,mix,kind,reason=''):
        # Only valid point-in-time observations; cancelled due to another winner is censored.
        if kind in ('accepted','refused','response_timeout'):
            return self.acceptance.update(event_id,x,mix,int(kind=='accepted'))
        if kind=='completed' or (kind=='failed' and reason=='executor_attributable'):
            return self.completion.update(event_id,x,mix,int(kind=='completed'))
        return False
    def propose(self,min_per_head=200):
        if min(self.acceptance.n,self.completion.n)<min_per_head: return None
        # 40/60 is a NEW conservative product hypothesis, not a result of prior study.
        return [project([.4*a+.6*c for a,c in zip(self.acceptance.w[j],self.completion.w[j])],
                        [v*.9 for v in p],[v*1.1 for v in p]) for j,p in enumerate(self.deployed)]

def as_basis_points(profiles,previous=None):
    # Largest remainder with integer version bounds, deterministic tie break.
    out=[]
    for j,p in enumerate(profiles):
        raw=[x*10000 for x in p]
        lo=[math.ceil(v*9000-1e-8) for v in previous[j]] if previous else [0]*25
        hi=[math.floor(v*11000+1e-8) for v in previous[j]] if previous else [10000]*25
        q=[max(l,min(h,math.floor(x+1e-9))) for x,l,h in zip(raw,lo,hi)]
        while sum(q)<10000:
            k=max((k for k in range(25) if q[k]<hi[k]),key=lambda k:(raw[k]-q[k],-k));q[k]+=1
        while sum(q)>10000:
            k=max((k for k in range(25) if q[k]>lo[k]),key=lambda k:(q[k]-raw[k],-k));q[k]-=1
        out.append(q)
    return out
