"""Adapter of supplied 25-factor policy. Unknown evidence uses explicit priors.
This is ranking of existing leads, not automatic contracting on unverified quotes.
"""
from sqlalchemy import select
from pathlib import Path
import json, math
from app import models as m, config
from app.services import matching, solution_matching
from app.services.dispatch_reference import engine, learning

PRIORS = dict.fromkeys(engine.IDS, .5)
VERSION = engine.CONFIG['version']
DEMO_MARKET=json.loads((Path(__file__).resolve().parents[2]/'data'/'demo_market.json').read_text(encoding='utf-8'))

def clip(v): return max(0.,min(1.,v))

def preference(passport, priority='balanced'):
    if priority == 'price': return [1.,0.,0.]
    if priority == 'speed': return [0.,0.,1.]
    if priority == 'experience': return [0.,1.,0.]
    return [0.,1.,0.]

def enrich(db,profiles):
    if not profiles: return
    from app.services import settlements
    by_id={p['id']:p for p in profiles}
    if settlements.demo_enabled():
        for uid,email in db.execute(select(m.User.id,m.User.email).where(m.User.id.in_(by_id))):
            slug=email.split('@')[0]
            if email.endswith('@example.test') and slug in DEMO_MARKET:
                by_id[uid]['_demo_fixture']=DEMO_MARKET[slug]
    for ev in db.scalars(select(m.DispatchObservation).join(m.Deal).where(m.Deal.provider_id.in_(by_id))):
        pid=ev.snapshot.get('provider_id')
        if pid in by_id and (ev.snapshot['provenance']=='synthetic')==settlements.demo_enabled():
            counts=by_id[pid].setdefault('_dispatch_events',{})
            counts[ev.kind]=counts.get(ev.kind,0)+1


def smooth(success,total): return (success+5)/(total+10)


def demo_features(passport,d,price,budget,finish,deadline):
    if 'cases' not in d: return {}
    # Synthetic reference values only. No fictional commercial evidence in normal mode.
    effort=d['effort']; payout=price # zero simulated commission, not actual financial terms
    pay=clip(payout/effort/(2*2000))
    return {'portfolio_similarity':d['similarity'], 'tech_compatibility':1.,'complexity_fit':1.,
        'ready_solution':d['coverage'],'industry_experience':d['cases']/(d['cases']+5),
        'process_experience':d['process_cases']/(d['process_cases']+5),
        'project_scale_fit':min(3,d['scale'])/max(3,d['scale']),'industry_requirements':1.,'verified_skills':1.,
        'price_value':clip(1-price/(2*100000)), 'pay_per_effort':pay,'economic_attractiveness':.7*pay+.3,
        'maintenance_cost':clip(1-d['maintenance']/(2*15000)), 'capacity':d['free_slots']/d['slots'],
        'response_speed':smooth(d['timely'],d['responses']), 'activity':math.exp(-d['age_hours']/24),
        'low_competition':1/(1+d['demand']/max(1,d['free_slots'])),
        'successful_orders':smooth(d['success'],d['completed']), 'low_cancellation_risk':1-smooth(d['cancelled'],d['completed']),
        'on_time_delivery':smooth(d['on_time'],d['completed']), 'acceptance_probability':smooth(d['accepted'],d['responses']),
        'quality':smooth(d['quality']*d['completed'],d['completed'])}


def snapshot(passport, profile, priority='balanced'):
    required=matching.tags(passport.get('skills',[]))
    checks, optional, skills, finish, deadline=matching.eligibility(passport,profile,required)
    price=profile.get('price_min_rub'); budget=passport.get('budget_rub')
    evidence=profile.get('verified_skill_evidence',{})
    covered,_=solution_matching.relevance(passport,profile.get('products',[])+[x.get('name','') for x in profile.get('offerings',[])])
    values={
        'technical_skills':len(required & skills)/len(required) if required else None,
        'tech_compatibility':None, # no verified preferred integration mapping yet
        'verified_skills':len(required & set(evidence))/len(required) if required and evidence else None,
        'industry_experience':None, # sector tags are not case counts
        'ready_solution':None, # product mentions are not verified scope coverage
        'budget_fit':(clip(1-price/budget) if budget else float(price==0)) if price is not None and budget is not None else None,
        'delivery_speed':clip(1-finish/deadline) if finish is not None and deadline else None,
        'industry_requirements':None,
        'maintenance_cost':None,
    }
    # Actual reviewed pilot outcomes, not claims. No rejected outcomes treated as attributable failures.
    outcomes=profile.get('reviewed_pilot_outcomes',{})
    accepted=outcomes.get('accepted',0)
    # Success-only samples are not a calibrated completion-rate denominator.
    if accepted and profile.get('_demo_fixture'):
        values['successful_orders']=(accepted+5)/(accepted+10)
    demo=profile.get('_demo_fixture')
    if demo and price is not None: values.update(demo_features(passport,demo,price,budget,finish,deadline))
    if demo and 'cases' in demo and accepted:
        values['successful_orders']=smooth(demo['success']+accepted,demo['completed']+accepted)
    events=profile.get('_dispatch_events',{})
    n=events.get('accepted',0)+events.get('refused',0)
    if n:
        initial_total=demo.get('responses',0) if demo else 0
        initial_success=demo.get('accepted',0) if demo else 0
        values['acceptance_probability']=smooth(initial_success+events.get('accepted',0),initial_total+n)
    x,missing=engine.features(values,PRIORS)
    mix=preference(passport,priority); weights=engine.mixed_weights(mix)
    return {'model_version':VERSION,'feature_schema_version':'bizit-25-adapter-v1','prior_version':'neutral-v1',
        'observed_at':m.now().isoformat()+'Z','features':dict(zip(engine.IDS,x)),'missing_ids':missing,
        'weights':dict(zip(engine.IDS,weights)),'mix':mix,'score':engine.score(x,mix),
        'filters':checks,'solution_mentions':covered,'provenance':'synthetic' if config.BIZIT_LOCAL_DEMO else 'registered_profile',
        'commercial_basis':'synthetic_quote_fixture' if demo else 'indicative_profile_not_binding_quote'}

def attach(passport, candidates, profiles, priority='balanced'):
    by_id={p['id']:p for p in profiles}
    for c in candidates:
        if c['id'] in by_id:
            c['dispatch']=snapshot(passport,by_id[c['id']],priority)
    return sorted(candidates,key=lambda c:(bool(c.get('unknown')),-c.get('dispatch',{}).get('score',0),-c.get('score',0),c['id']))

def observe(db,deal,kind):
    snap=deal.terms.get('dispatch_snapshot')
    if not snap or kind not in ('accepted','refused','completed'): return
    key=deal.terms.get('consent_id','')+':'+kind
    if not db.get(m.DispatchObservation,key):
        event=m.DispatchObservation(id=key,deal_id=deal.id,kind=kind,snapshot=snap,learning_preview={})
        db.add(event)
        db.flush()
        event.learning_preview=learner_state(db) # durable per-event audit; active model unchanged

def learner_state(db, *, demo=None):
    # Event log is durable; replay deterministic and exactly once per event ID.
    demo=config.BIZIT_LOCAL_DEMO if demo is None else demo
    learner=learning.Learner()
    for event in db.scalars(select(m.DispatchObservation).order_by(m.DispatchObservation.created_at,m.DispatchObservation.id)):
        snap=event.snapshot
        if (snap['provenance']=='synthetic') != demo: continue
        learner.observe(event.id,[snap['features'][k] for k in engine.IDS],snap['mix'],event.kind)
    # Preview only: source requires 200 mature labels per head before candidate generation.
    preview=[]
    for j,p in enumerate(engine.BASE):
        q=learning.project([.4*a+.6*c for a,c in zip(learner.acceptance.w[j],learner.completion.w[j])], [v*.9 for v in p],[v*1.1 for v in p])
        preview.append(q)
    base=learning.as_basis_points(engine.BASE)
    proposed=learning.as_basis_points(preview,engine.BASE)
    deltas={mode:[{'id':k,'name':engine.CONFIG['criteria'][i]['name'],'before_bps':base[j][i],'after_bps':proposed[j][i],'delta_bps':proposed[j][i]-base[j][i]} for i,k in enumerate(engine.IDS)] for j,mode in enumerate(engine.MODES)}
    return {'active_version':VERSION,'acceptance_labels':learner.acceptance.n,'completion_labels':learner.completion.n,
        'candidate_ready':learner.propose() is not None,'auto_promote':False,'preview_only':True,'profiles':deltas}
