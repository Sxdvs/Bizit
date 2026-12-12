from app.schemas import hypothesis_identity, normalize_legacy_passport

HYPOTHESIS_REQUIRED = {
    'action':'действие', 'expected_effect':'ожидаемый эффект', 'basis':'основание',
    'risk':'риск', 'applicability':'условия применимости', 'sample':'выборка',
    'comparison':'с чем сравнить', 'measurement':'измерение', 'success':'условие подтверждения',
    'falsification':'условие опровержения', 'probability_reason':'почему вероятность не оценена',
}


def hypothesis_gaps(hypotheses):
    if len(hypotheses) != 4 or any(not isinstance(item,dict) for item in hypotheses):
        return ['четыре структурированные гипотезы']
    missing = []
    for key in ('id','title','action'):
        values = [hypothesis_identity(h.get(key)) for h in hypotheses]
        if not all(values) or len(set(values)) != 4:
            missing.append('четыре разных гипотезы: '+key)
    for h in hypotheses:
        incomplete = [label for field,label in HYPOTHESIS_REQUIRED.items() if not h.get(field)]
        if h.get('probability') is not None:
            incomplete.append('вероятность без подтверждённых данных недопустима')
        if h.get('success') and hypothesis_identity(h.get('success')) == hypothesis_identity(h.get('falsification')):
            incomplete.append('разные условия подтверждения и опровержения')
        if any(not ref.get('relevance') for ref in h.get('source_refs', [])):
            incomplete.append('связь карточки источника с гипотезой')
        if incomplete:
            missing.append(f"Гипотеза {h.get('id', '?')} ({', '.join(incomplete)})")
    if all(h.get('constraints_fit') == 'conflict' for h in hypotheses):
        missing.append('гипотеза без известного нарушения обязательных ограничений')
    return missing


def passport_checks(passport):
    passport = normalize_legacy_passport(passport)
    required = {
        'task': {'industry':'отрасль', 'process':'текущий процесс', 'pain':'проблема', 'goal':'цель'},
        'requirements': {'skills':'компетенции', 'data':'исходные данные', 'constraints':'ограничения'},
    }
    checks = {
        section: [label for field, label in fields.items()
                  if not passport.get(field) or (isinstance(passport[field], str) and not passport[field].strip())]
        for section, fields in required.items()
    }
    metrics = checks['metrics'] = []
    if not passport.get('metrics'):
        metrics.append('измеримые критерии приёмки (KPI)')
    for metric in passport.get('metrics', []):
        incomplete = [
            label for field, label in (
                ('unit', 'единица'), ('target', 'цель'), ('operator', 'сравнение'),
                ('method', 'метод измерения'), ('source', 'источник данных'),
                ('period','период'), ('sample','выборка'), ('responsible','ответственный'),
                ('baseline_source','источник или план замера базы'),
            ) if metric.get(field) is None
        ]
        if metric.get('baseline') is not None and metric.get('baseline_origin','unknown') == 'unknown':
            incomplete.append('происхождение исходного значения')
        if incomplete:
            metrics.append(f"KPI «{metric['name']}» ({', '.join(incomplete)})")
    for requirement in passport.get('requirements', []):
        if requirement.get('priority') == 'must' and not requirement.get('acceptance'):
            checks['requirements'].append(f"критерий приёмки «{requirement['title']}»")
    hypotheses = passport.get('hypotheses', [])
    checks['hypotheses'] = hypothesis_gaps(hypotheses)
    recommendation = checks['recommendation'] = []
    recommended = passport.get('recommendation_id')
    if not passport.get('recommendation_reason'):
        recommendation.append('обоснование рекомендации для первой проверки')
    if recommended and not any(h.get('id') == recommended and h.get('constraints_fit') != 'conflict' for h in hypotheses):
        recommendation.append('рекомендация без известного нарушения ограничений')
    return checks


def passport_gaps(passport):
    return [gap for gaps in passport_checks(passport).values() for gap in gaps]


def provider_completeness(profile):
    criteria = {
        'identity': bool(profile.get('company') and profile.get('industries')),
        'competencies': bool(profile.get('skills') or profile.get('competencies')),
        'evidence': bool(profile.get('evidence') or any(
            claim.get('reference') or claim.get('outcome') for claim in profile.get('evidence_claims', [])
        )),
        'delivery': all(profile.get(field) is not None for field in ('price_min_rub', 'available_days', 'delivery_days')),
    }
    return {'filled': sum(criteria.values()), 'total': len(criteria), 'sections': criteria}
