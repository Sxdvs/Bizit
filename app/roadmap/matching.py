from collections import Counter
from datetime import datetime, timedelta, timezone
from math import exp, fsum, isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import func, select

from app import models as m
from app.roadmap import models as r
from app.roadmap.common import db_now, digest, event, fail, finish, lock_project, read_policy, replay, require, utc
from app.services.matching import tag, tags

CONFIG = read_policy('dispatch_config_v1.json')
MODES = ('economy', 'balanced', 'urgent')
FEATURE_IDS = tuple(item['id'] for item in CONFIG['criteria'])
WEIGHT_VERSION = CONFIG['version']
FEATURE_VERSION = 'bizit-dispatch-features-v1'
PRIOR_VERSION = 'bizit-neutral-v1'
RUN_TTL = timedelta(hours=2)
SYNTHETIC_HYPOTHESIS = 'H1'
PRIOR_POLICY = read_policy('learning_policy.json')['optional_prior']
PRIOR = PRIOR_POLICY['probability']
PRIOR_COUNT = PRIOR_POLICY['pseudo_observations']
PROFILES = CONFIG['profiles']
if len(set(FEATURE_IDS)) != 25 or any(
    set(PROFILES[mode]) != set(FEATURE_IDS) or sum(PROFILES[mode].values()) != 10_000
    for mode in MODES
):
    raise RuntimeError('Invalid Smart Dispatch weights')


class SmartMatchRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    pipeline: Literal['smart']
    passport_version: int = Field(ge=1, strict=True)
    mix: dict[Literal['economy', 'balanced', 'urgent'], Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)]] | None = None

    @model_validator(mode='after')
    def check_mix(self):
        normalize_mix(self.mix)
        return self


def normalize_mix(mix):
    if mix is None:
        return {'economy': 0.0, 'balanced': 1.0, 'urgent': 0.0}
    if set(mix) != set(MODES) or not all(isfinite(x) and 0 <= x <= 1 for x in mix.values()):
        raise ValueError('Укажите веса всех трёх режимов от 0 до 1')
    total = fsum(mix.values())
    if abs(total - 1) > 1e-8:
        raise ValueError('Сумма весов режимов должна равняться 1')
    return {mode: mix[mode] / total for mode in MODES}


def mixed_weights(mix, profiles=PROFILES):
    return {k: fsum(mix[mode] * profiles[mode][k] / 10_000 for mode in MODES) for k in FEATURE_IDS}


def clip(x):
    return min(1.0, max(0.0, x))


def score(values, mix, profiles=PROFILES):
    weights = mixed_weights(mix, profiles)
    return clip(fsum(values[k] * weights[k] for k in FEATURE_IDS))


def order_key(economic, waiting, urgency, relevance, created_at, order_id):
    priority = .25 * economic + .4125 * waiting + .225 * urgency + .1125 * relevance
    return (-(waiting >= .75), -priority, created_at, order_id)


def ready_passport(db, project, version):
    p = project.passport
    decision = p.get('decision') or {}
    history = db.get(m.ProjectVersion, (project.id, version))
    if (project.status != 'confirmed' or project.version != version or decision.get('version') != version
            or decision.get('confirmed_by') != project.owner_id or not history or p != history.passport
            or not any(h['id'] == decision.get('hypothesis_id') and h.get('constraints_fit') != 'conflict'
                       for h in p.get('hypotheses', []))):
        fail(409, 'PASSPORT_NOT_CURRENT', 'Подтвердите текущую версию паспорта и выберите гипотезу')
    try:
        confirmed = datetime.fromisoformat(decision['confirmed_at'])
        if confirmed.tzinfo is None:
            raise ValueError
        confirmed = confirmed.astimezone(timezone.utc).replace(tzinfo=None)
        budget, days = p['budget_rub'], p['deadline_days']
        if type(budget) is not int or budget < 0 or type(days) is not int or not 1 <= days <= 3650:
            raise ValueError
        return p, budget * 100, confirmed + timedelta(days=days)
    except (KeyError, ValueError, TypeError, OverflowError):
        fail(409, 'LIMITS_REQUIRED', 'Укажите подтверждённые бюджет и срок')


def current_profile(db, provider_id):
    return db.scalar(select(r.ProfileVersion).where(r.ProfileVersion.provider_id == provider_id)
                     .order_by(r.ProfileVersion.version.desc()).limit(1))


def current_quote(db, project_id, provider_id):
    return db.scalar(select(r.QuoteVersion)
                     .where(r.QuoteVersion.project_id == project_id, r.QuoteVersion.provider_id == provider_id)
                     .order_by(r.QuoteVersion.version.desc()).limit(1))


def available_slots(db, profile):
    reserved = db.scalar(select(func.count()).select_from(r.Assignment).where(
        r.Assignment.provider_id == profile.provider_id, r.Assignment.released_at.is_(None)
    ))
    return profile.capacity - reserved


def fit_check(passport, provider, profile, now):
    if (provider.role != 'provider' or not profile or not profile.opt_in or profile.source != 'synthetic-stage4'
            or profile.observed_at > now or profile.available_until <= now or profile.profile_hash != digest(provider.profile)):
        return 'PROFILE_NOT_CURRENT'
    checks = profile.checks
    if not isinstance(checks, dict) or not isinstance(checks.get('skills'), dict) or any(
        type(level) is not int or not 1 <= level <= 4 for level in checks['skills'].values()
    ):
        return 'PROFILE_NOT_CURRENT'
    if any(not isinstance(checks.get(name, []), list) for name in ('integrations', 'security', 'operations')):
        return 'PROFILE_NOT_CURRENT'
    if checks.get('access_allowed') is not True or checks.get('blocked') is not False:
        return 'ACCESS_NOT_VERIFIED'
    verified = checks.get('skills', {})
    if any(not verified.get(k, 0) for k in tags(passport.get('skills', []))):
        return 'REQUIRED_SKILL'
    tracks = {
        'functional': verified, 'integration': checks.get('integrations', []),
        'security': checks.get('security', []), 'operational': checks.get('operations', []),
    }
    for requirement in passport.get('requirements', []):
        if requirement.get('priority') != 'must':
            continue
        capability = tag(requirement.get('capability') or '')
        category = requirement['category']
        has_capability = capability in tracks[category]
        if category == 'functional':
            has_capability = verified.get(capability, 0) >= max(1, requirement.get('minimum_level') or 0)
        if not capability or not has_capability:
            return 'REQUIRED_' + {'functional': 'SKILL', 'integration': 'INTEGRATION',
                                  'security': 'SECURITY', 'operational': 'OPERATIONS'}[category]
    return None


def quote_check(project, budget, deadline, provider, profile, quote, now):
    # Quotes from the local adapter are bound to the fixture's XLSX hypothesis.
    if (project.passport['decision']['hypothesis_id'] != SYNTHETIC_HYPOTHESIS or quote is None
            or quote.passport_version != project.version or quote.profile_version != profile.version
            or quote.observed_at > now or quote.valid_until <= now):
        return 'NEEDS_QUOTE'
    if quote.currency != 'RUB':
        return 'CURRENCY'
    if (not 0 <= quote.price_minor <= budget or quote.price_minor == 0 and
            (provider.profile.get('kind') != 'talent' or provider.profile.get('free_poc') is not True)):
        return 'BUDGET'
    if (not 1 <= quote.duration_days <= 3650 or now + timedelta(days=quote.duration_days) > deadline
            or quote.price_minor == 0 and quote.duration_days > 14):
        return 'DEADLINE'
    return None


def coverage(targets, supported):
    if not targets:
        return 1.0
    return None if supported is None else len(targets.intersection(supported)) / len(targets)


Nonnegative = Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]
Level = Annotated[int, Field(ge=1, le=4, strict=True)]


class Cohort(BaseModel):
    observations: int = Field(gt=0, strict=True)
    successes: Nonnegative

    @model_validator(mode='after')
    def limit(self):
        if self.successes > self.observations:
            raise ValueError('Invalid observed cohort')
        return self

    def smoothed(self):
        return (self.successes + PRIOR_COUNT * PRIOR) / (self.observations + PRIOR_COUNT)


class FeatureEvidence(BaseModel):
    model_config = ConfigDict(extra='ignore')
    portfolio_cosines: list[Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]] = Field(default_factory=list)
    task_complexity: Level | None = None
    verified_complexity: tuple[Level, Level] | None = None
    scope_items: set[str] | None = None
    proven_module_items: set[str] | None = None
    industry_cases: Annotated[int, Field(ge=0, strict=True)] | None = None
    process_cases: Annotated[int, Field(ge=0, strict=True)] | None = None
    task_scale: Positive | None = None
    matched_case_scales: list[Positive] = Field(default_factory=list)
    reference_price_minor: Positive | None = None
    net_payout_minor: Nonnegative | None = None
    effort_hours: Positive | None = None
    reference_hourly_minor: Positive | None = None
    commercial_preferences: set[str] | None = None
    commercial_fit: set[str] | None = None
    maintenance_required: bool | None = None
    maintenance_minor: Nonnegative | None = None
    maintenance_reference_minor: Positive | None = None
    pending_demand: Nonnegative | None = None
    response_speed: Cohort | None = None
    successful_orders: Cohort | None = None
    cancellation_risk: Cohort | None = None
    on_time_delivery: Cohort | None = None
    acceptance_probability: Cohort | None = None
    quality: Cohort | None = None


def quote_features(raw, price, free):
    pay_per_effort = None
    if raw.net_payout_minor is not None and raw.net_payout_minor <= price and raw.effort_hours and raw.reference_hourly_minor:
        pay_per_effort = clip(raw.net_payout_minor / raw.effort_hours / (2 * raw.reference_hourly_minor))
    commercial_fit = None if raw.commercial_preferences is None else coverage(
        raw.commercial_preferences, raw.commercial_fit
    )
    maintenance = None
    if raw.maintenance_required is False:
        maintenance = 1.0
    elif raw.maintenance_required and raw.maintenance_minor is not None and raw.maintenance_reference_minor:
        maintenance = clip(1 - raw.maintenance_minor / (2 * raw.maintenance_reference_minor))
    return {
        'price_value': clip(1 - price / (2 * raw.reference_price_minor)) if raw.reference_price_minor else None,
        'pay_per_effort': pay_per_effort,
        'economic_attractiveness': .7 * pay_per_effort + .3 * commercial_fit
        if pay_per_effort is not None and commercial_fit is not None else None,
        'maintenance_cost': maintenance,
        'low_competition': 1 / (1 + raw.pending_demand / max(1, free)) if raw.pending_demand is not None else None,
    }


def experience_features(raw):
    complexity = None
    if raw.task_complexity and raw.verified_complexity:
        lo, hi = raw.verified_complexity
        if lo <= hi:
            distance = max(lo - raw.task_complexity, raw.task_complexity - hi, 0)
            complexity = clip(1 - distance / 4)
    values = {
        'portfolio_similarity': clip((max(raw.portfolio_cosines) + 1) / 2) if raw.portfolio_cosines else None,
        'complexity_fit': complexity,
        'ready_solution': coverage(raw.scope_items, raw.proven_module_items) if raw.scope_items is not None else None,
        'project_scale_fit': max(min(raw.task_scale, case) / max(raw.task_scale, case)
                                 for case in raw.matched_case_scales)
        if raw.task_scale and raw.matched_case_scales else None,
        'low_cancellation_risk': 1 - raw.cancellation_risk.smoothed() if raw.cancellation_risk else None,
    }
    for key in ('industry', 'process'):
        count = getattr(raw, f'{key}_cases')
        values[f'{key}_experience'] = count / (count + 5) if count is not None else None
    for key in ('response_speed', 'successful_orders', 'on_time_delivery', 'acceptance_probability', 'quality'):
        cohort = getattr(raw, key)
        values[key] = cohort.smoothed() if cohort else None
    return values


def optional_inputs(checks):
    # Reject malformed values independently so one broken input cannot mask another observation.
    evidence = checks.get('feature_evidence') or {}
    clean = {}
    if isinstance(evidence, dict):
        for key in FeatureEvidence.model_fields.keys() & evidence.keys():
            try:
                entry = FeatureEvidence.model_validate({key: evidence[key]})
            except ValidationError:
                continue
            clean[key] = getattr(entry, key)
    return FeatureEvidence.model_validate(clean)


def features(passport, provider, profile, quote, budget, deadline, free, now):
    checks = profile.checks
    optional = [x for x in passport.get('requirements', []) if x.get('priority') != 'must']
    preferred = {
        group: tags(x.get('capability') or x['title'] for x in optional if x['category'] == group)
        for group in ('functional', 'integration', 'operational')
    }
    relevant = tags(passport.get('skills', [])) | preferred['functional']
    claims = relevant & tags(provider.profile.get('skills', []))
    values = dict.fromkeys(FEATURE_IDS)
    values.update(
        technical_skills=coverage(preferred['functional'], checks.get('skills')),
        tech_compatibility=coverage(preferred['integration'], checks.get('integrations')),
        industry_requirements=coverage(preferred['operational'], checks.get('operations')),
        verified_skills=coverage(claims, checks['skills']) if claims else None,
        budget_fit=clip(1 - quote.price_minor / budget) if budget else 1.0,
        capacity=clip(free / profile.capacity),
        delivery_speed=clip(1 - (timedelta(days=quote.duration_days) / (deadline - now))),
        activity=exp(-(now - profile.observed_at).total_seconds() / 86_400),
    )
    raw = optional_inputs(checks)
    values.update(quote_features(raw, quote.price_minor, free))
    values.update(experience_features(raw))
    missing = [key for key, value in values.items() if value is None]
    return {key: PRIOR if value is None else value for key, value in values.items()}, missing


def revalidate(db, project, snapshot, now):
    provider = db.get(m.User, snapshot.provider_id, populate_existing=True)
    profile = current_profile(db, provider.id)
    quote = current_quote(db, project.id, provider.id)
    run = db.get(m.MatchRun, snapshot.run_id)
    if project.version != run.project_version or project.status != 'confirmed':
        return 'STALE'
    if (fit_check(project.passport, provider, profile, now) or profile.version != snapshot.profile_version
            or not quote or quote.version != snapshot.quote_version):
        return 'STALE'
    _, budget, deadline = ready_passport(db, project, run.project_version)
    if quote_check(project, budget, deadline, provider, profile, quote, now):
        return 'STALE'
    return 'CAPACITY_LOST' if available_slots(db, profile) <= 0 else None


def read_run(db, project):
    require(4)
    latest = db.scalar(select(m.MatchRun).where(m.MatchRun.project_id == project.id)
                       .order_by(m.MatchRun.created_at.desc(), m.MatchRun.id.desc()).limit(1))
    if not latest or latest.result.get('pipeline') != 'smart':
        return {'state': 'NOT_RUN', 'top': []}
    view = latest.result['view']
    if (project.version != latest.project_version or project.status != 'confirmed'
            or datetime.fromisoformat(view['valid_until']).replace(tzinfo=None) <= db_now(db)):
        return {**view, 'state': 'EXPIRED'}
    return view


def run(db, project, actor, body, key, legacy_evaluate):
    require(4)
    lock_project(db, project)
    command = replay(db, actor, 'smart_match', key, [project.id, body.model_dump()])
    if command.result is not None:
        return command.result
    passport, budget, deadline = ready_passport(db, project, body.passport_version)
    now = db_now(db)
    last_created = db.scalar(select(func.max(m.MatchRun.created_at)).where(m.MatchRun.project_id == project.id))
    created_at = max(m.now(), last_created + timedelta(microseconds=1)) if last_created else m.now()
    mix = normalize_mix(body.mix)
    reasons = Counter()
    found = []
    providers = db.scalars(select(m.User).where(m.User.role == 'provider', m.User.id != actor).order_by(m.User.id))
    for provider in providers:
        profile = current_profile(db, provider.id)
        reason = fit_check(passport, provider, profile, now)
        if reason:
            reasons[reason] += 1
            continue
        quote = current_quote(db, project.id, provider.id)
        reason = quote_check(project, budget, deadline, provider, profile, quote, now)
        if reason:
            reasons[reason] += 1
            continue
        free = available_slots(db, profile)
        if free <= 0:
            reasons['CAPACITY'] += 1
            continue
        values, missing = features(passport, provider, profile, quote, budget, deadline, free, now)
        found.append((score(values, mix), provider, profile, quote, values, missing))
    found.sort(key=lambda result: (-result[0], result[1].id))
    selection = found[:3]
    valid_until = min([now + RUN_TTL, deadline] + [min(item[3].valid_until, item[2].available_until)
                                                   for item in selection])
    run_id = m.uid()
    view = {
        'id': run_id, 'pipeline': 'smart', 'project_version': project.version,
        'state': ('EXPIRED' if deadline <= now else 'READY' if selection else
                  'NEEDS_QUOTE' if reasons['NEEDS_QUOTE'] else 'NO_ELIGIBLE'),
        'valid_until': utc(valid_until), 'eligible_count': len(found), 'reasons': dict(reasons),
        'mix': mix, 'weights_version': WEIGHT_VERSION, 'top': [],
    }
    baseline, _ = legacy_evaluate(db, project, 'balanced')
    record = m.MatchRun(id=run_id, project_id=project.id, project_version=project.version, created_at=created_at, result={})
    db.add(record)
    db.flush()
    for rank, (value, provider, profile, quote, values, missing) in enumerate(found, 1):
        trace = {
            'observed_at': utc(now), 'project_deadline': utc(deadline), 'schema': FEATURE_VERSION, 'normalization': 'v1', 'priors': PRIOR_VERSION,
            'weights_version': WEIGHT_VERSION, 'mix': mix, 'values': values, 'missing': missing,
            'score': value, 'adjusted_score': value, 'exposure_count': 0, 'source': profile.source,
            'reason': 'VERIFIED_REQUIRED_CHECKS', 'profile_version': profile.version,
            'quote_version': quote.version, 'quote_valid_until': utc(quote.valid_until),
            'price_minor': quote.price_minor, 'currency': quote.currency, 'duration_days': quote.duration_days,
        }
        db.add(r.FeatureSnapshot(run_id=run_id, provider_id=provider.id, profile_version=profile.version,
                                 quote_version=quote.version, eligible_rank=rank, trace=trace))
        if rank <= 3:
            view['top'].append({
                'id': provider.id, 'name': provider.name, 'score': round(value * 100, 2),
                'price_minor': quote.price_minor, 'currency': quote.currency, 'duration_days': quote.duration_days,
                'missing_count': len(missing), 'quote_valid_until': utc(quote.valid_until),
            })
    record.result = {'pipeline': 'smart', 'view': view, 'project_snapshot': passport,
                     'baseline_top_ids': [x['id'] for x in baseline['top']]}
    event(db, 'MatchSnapshotRecorded', run_id, project.version, actor, key=f'match:{run_id}', command=key,
          refs={'project_version': project.version, 'feature_schema_version': FEATURE_VERSION,
                'weights_version': WEIGHT_VERSION})
    return finish(db, command, view)
