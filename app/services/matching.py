from functools import lru_cache
import unicodedata

FORMULA_VERSION = 'bizit-2'
WEIGHTS = {
    'balanced':   dict(T=25,D=20,E=15,R=15,C=10,B=10,A=5),
    'price':      dict(T=20,D=15,E=10,R=10,C=10,B=30,A=5),
    'experience': dict(T=20,D=25,E=25,R=15,C=5,B=5,A=5),
    'speed':      dict(T=20,D=15,E=10,R=10,C=10,B=10,A=25),
}


@lru_cache(maxsize=4096)
def tag(value):
    value = unicodedata.normalize('NFKC', value).casefold().replace('ё', 'е')
    return ' '.join('1c' if part == '1с' else part for part in value.split())


def tags(values):
    return {normalized for value in values if (normalized := tag(value))}


def threshold(value, limit):
    if value is None or limit is None:
        return 'unknown'
    return 'pass' if value <= limit else 'fail'


def eligibility(passport, provider, required):
    competencies = {tag(item['name']): item.get('level') for item in provider.get('competencies', [])}
    skills = tags(provider.get('skills', [])) | {
        name for name, level in competencies.items() if level != 0
    }
    skills -= {name for name, level in competencies.items() if level == 0}
    start = provider.get('available_days')
    duration = provider.get('delivery_days')
    finish = start + duration if start is not None and duration is not None else None
    price, budget = provider.get('price_min_rub'), passport.get('budget_rub')
    deadline = passport.get('deadline_days')
    filters = {'Компетенции': 'pass' if required and required <= skills else 'fail'}
    filters['Бюджет пилота'] = threshold(price, budget)
    if budget == 0:
        filters['Бюджет пилота'] = 'pass' if (
            provider.get('kind') == 'talent' and provider.get('free_poc') and price == 0
        ) else 'fail'
        deadline = min(deadline, 14) if deadline is not None else 14
    filters['Завершение к сроку'] = (
        'fail' if deadline is not None and start is not None and start >= deadline
        else threshold(finish, deadline)
    )

    optional = []
    requirements = passport.get('requirements', [])
    if requirements:
        integrations = tags(value for item in provider.get('offerings', []) for value in item.get('integrations', []))
        controls = tags(provider.get('declared_controls', []))
        tracks = {'functional':skills, 'integration':integrations, 'security':controls, 'operational':controls}
    for number, requirement in enumerate(requirements, start=1):
        key = tag(requirement.get('capability') or '')
        level = requirement.get('minimum_level')
        category = requirement['category']
        level_value = competencies.get(key)
        if not key or key not in tracks[category]:
            verdict = 'fail' if category == 'functional' and level_value == 0 else 'unknown'
        elif level is None:
            verdict = 'pass'
        elif level_value is None:
            verdict = 'unknown'
        else:
            verdict = 'pass' if level_value >= level else 'fail'
        if requirement.get('priority') == 'must':
            filters[f"Требование {number}: {requirement['title']}"] = verdict
        else:
            optional.append(verdict)

    return filters, optional, skills, finish, deadline


def assess(passport, provider, priority, *, prepared=None, required=None):
    if required is None:
        required = tags(passport.get('skills', []))
    filters, optional, skills, finish, deadline = prepared or eligibility(passport, provider, required)
    start, duration = provider.get('available_days'), provider.get('delivery_days')
    price, budget = provider.get('price_min_rub'), passport.get('budget_rub')

    industry = passport.get('industry')
    industries = tags(provider.get('industries', []))
    domain = int(tag(industry) in industries) * 100 if industry and industries else None
    price_fit = None if price is None or budget is None else (
        100 if budget == 0 and price == 0 else max(0, 100 * (budget-price) / budget) if budget else 0
    )
    speed_fit = None if finish is None or deadline is None else max(0,100 * (deadline-finish) / deadline)
    completeness_fields = ('price_min_rub','available_days','delivery_days','company')
    completeness = 25 * sum(provider.get(field) not in (None, '') for field in completeness_fields)
    tech_known = sum(item != 'unknown' for item in optional) + len(required)
    tech_total = len(optional) + len(required)
    tech_low = 100 * (sum(item == 'pass' for item in optional) + len(required & skills)) / max(tech_total, 1)
    tech_high = tech_low + 100 * (tech_total-tech_known) / max(tech_total, 1)
    evidence = provider.get('verified_skill_evidence',{})
    relevant = {name:evidence[name] for name in sorted(required & evidence.keys())}
    evidence_score = sum(relevant.values())*25/len(required) if relevant else None
    evidence_high = (sum(relevant.values())*25+100*(len(required)-len(relevant)))/max(len(required),1)
    outcomes = provider.get('reviewed_pilot_outcomes',{})
    accepted, rejected = outcomes.get('accepted',0), outcomes.get('rejected',0)
    reputation = 100*(accepted+1)/(accepted+rejected+2) if accepted+rejected else None
    criteria = {'T':tech_low,'D':domain,'E':evidence_score,'R':reputation,'C':completeness,'B':price_fit,'A':speed_fit}
    weights = WEIGHTS[priority]
    low = sum(weights[key] * (value or 0) for key,value in criteria.items()) / 100
    upper = {**criteria,'T':tech_high,'E':evidence_high if relevant else None}
    high = sum(weights[key] * (100 if value is None else value)
               for key,value in upper.items()) / 100
    unknown = [name for name, state in filters.items() if state == 'unknown']
    failed = [name for name, state in filters.items() if state == 'fail']
    return {
        'id':provider['id'], 'name':provider.get('company') or provider.get('name'),
        'price_min_rub':price, 'implementation_min_rub':provider.get('implementation_min_rub'),
        'available_days':start, 'delivery_days':duration, 'finish_days':finish,
        'kind':provider.get('kind'), 'free_poc':provider.get('free_poc',False),
        'score':round(low,1), 'score_max':round(high,1), 'criteria':criteria,
        'competency_score_max':round(tech_high,1),
        'filters':filters, 'unknown':unknown, 'failed':failed,
        'verification':'reviewed_evidence' if relevant else 'self_reported',
        'evidence_levels':relevant,'pilot_outcomes':{'accepted':accepted,'rejected':rejected},
    }


def evaluate(passport, providers, priority='balanced', *, enrich=None, summarize_excluded=False):
    required = tags(passport.get('skills', []))
    prepared = [(provider, eligibility(passport, provider, required)) for provider in providers]
    if enrich:
        enrich([provider for provider, checks in prepared if 'fail' not in checks[0].values()])
    candidates = []
    for provider, checks in prepared:
        filters = checks[0]
        if summarize_excluded and 'fail' in filters.values():
            candidates.append({'id': provider['id'], 'filters': filters,
                               'failed': [key for key, status in filters.items() if status == 'fail']})
        else:
            candidates.append(assess(passport, provider, priority, prepared=checks, required=required))
    eligible = sorted((item for item in candidates if not item['failed']),
                      key=lambda item:(bool(item['unknown']),-item['score'],-item['score_max'],item['id']))
    return {
        'formula_version':FORMULA_VERSION, 'weights':WEIGHTS[priority], 'priority':priority,
        'top':[item for item in eligible if not item['unknown']][:3],
        'needs_clarification':[item for item in eligible if item['unknown']],
        'excluded':[item for item in candidates if item['failed']],
    }


def rank(passport, providers, priority='balanced'):
    return evaluate(passport, providers, priority)['top']
