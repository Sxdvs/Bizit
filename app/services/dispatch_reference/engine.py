"""Reference, dependency-free policy math. Inputs are point-in-time validated features."""
import json, math
from pathlib import Path
from dataclasses import dataclass
from typing import Mapping

CONFIG = json.loads(Path(__file__).with_name('dispatch_config_v1.json').read_text())
IDS = tuple(c['id'] for c in CONFIG['criteria'])
MODES = ('economy','balanced','urgent')
BASE = [[CONFIG['profiles'][m][k]/10000 for k in IDS] for m in MODES]

def unit(x):
    x=float(x)
    if not math.isfinite(x) or not 0 <= x <= 1: raise ValueError('expected finite [0,1]')
    return x

def mix_normalize(mix=None):
    a=[0.,1.,0.] if mix is None else list(map(float,mix))
    if len(a)!=3 or any(not math.isfinite(x) or x<0 for x in a) or sum(a)<=0: raise ValueError('invalid preference mix')
    return [x/sum(a) for x in a]

def features(values: Mapping[str,float], priors=None):
    """Missing optional values use explicit priors, never silently zero. Return missing IDs."""
    priors=priors or {}; missing=[]; x=[]
    for k in IDS:
        v=values.get(k)
        if v is None:
            if k not in priors: raise ValueError('no value or explicit prior: '+k)
            v=priors[k]; missing.append(k)
        x.append(unit(v))
    return x,missing

def mixed_weights(mix=None, profiles=BASE):
    a=mix_normalize(mix)
    if len(profiles)!=3 or any(len(p)!=25 or abs(sum(p)-1)>1e-8 or any(not math.isfinite(v) or v<0 for v in p) for p in profiles): raise ValueError('invalid profiles')
    return [sum(a[j]*profiles[j][k] for j in range(3)) for k in range(25)]

def score(x,mix=None,profiles=BASE):
    if len(x)!=25: raise ValueError('25 features required')
    return sum(unit(v)*w for v,w in zip(x,mixed_weights(mix,profiles)))

def priority(economic,waiting,urgency,relevance):
    e,w,u,r=map(unit,(economic,waiting,urgency,relevance))
    return .25*e+.4125*w+.225*u+.1125*r

def order_key(economic,waiting,urgency,relevance,created_at,order_id):
    return (-(waiting>=.75),-priority(economic,waiting,urgency,relevance),created_at,str(order_id))

@dataclass(frozen=True)
class Candidate:
    executor_id: str
    x: tuple
    verified: bool  # aggregate of ALL mandatory checks; missing = False
    price_minor: int
    net_payout_minor: int
    effort_hours: float
    finish_at: int
    free_slots: int
    quote_valid_until: int
    quote_version: str='1'

def eligible(c,budget_minor,deadline,now):
    return (c.verified and 0<=c.net_payout_minor<=c.price_minor<=budget_minor and
            math.isfinite(c.effort_hours) and c.effort_hours>0 and now<c.finish_at<=deadline and
            c.free_slots>0 and c.quote_valid_until>now)

def rank(candidates,budget_minor,deadline,now,mix=None,profiles=BASE,attempted=(),exposure=None):
    exposure=exposure or {}; attempted=set(attempted); out=[]
    for c in candidates:
        if c.executor_id in attempted or not eligible(c,budget_minor,deadline,now): continue
        r=score(c.x,mix,profiles)
        out.append((c,r,r-.035*max(0,exposure.get(c.executor_id,0))))
    return sorted(out,key=lambda a:(-a[2],-a[1],a[0].executor_id))

def economic_score(c,reference_rate_minor):
    """Monotonic saturation at twice reference rate; reference from comparable tasks, not budget."""
    if not math.isfinite(reference_rate_minor) or reference_rate_minor<=0 or not math.isfinite(c.effort_hours) or c.effort_hours<=0: raise ValueError('invalid reference or effort')
    return min(1.,max(0.,c.net_payout_minor/c.effort_hours/(2*reference_rate_minor)))
