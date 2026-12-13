"""Conservative solution discovery for quick diagnostics; no external calls.
Transactional eligibility remains in matching.py and is not relaxed here.
"""
import re
from app.services import matching, registry

# Explicit, auditable phrase families. Broad labels (AI/IT/automation) alone are not evidence.
FAMILIES = {
    'ocr': ('ocr','распознавание документов','распознавание текста','распознавание полей','извлечение текста','document ai','document recognition','обработка накладных','обработка текстовых накладных','ввод накладных','перенос накладных','автоматизация документооборота','обработка документов','распознавание накладных'),
    '1c': ('1с','1c','интеграция с 1с','1с предприятие'),
    'crm': ('crm','срм','битрикс24','amocrm','управление клиентами','учет клиентов','учет заявок','обработка заявок'),
    'vision': ('компьютерное зрение','computer vision','машинное зрение','видеоаналитика','video analytics','контроль сиз','детекция объектов','контроль качества по видео'),
    'chatbot': ('чат бот','чатбот','chatbot','голосовой бот','бот поддержки','виртуальный ассистент','чат боты'),
    'erp': ('erp','mes','планирование производства','управление производством','системы управления производством'),
    'analytics': ('bi','business intelligence','аналитика данных','бизнес аналитика','дашборд','дашборды','аналитическая отчетность'),
    'logistics': ('складская логистика','складской учет','учет остатков','сверка остатков','управление складом','wms','управление запасами','оптимизация маршрутов','логистика'),
    'security': ('кибербезопасность','информационная безопасность','cybersecurity','защита информации','аудит безопасности'),
    'web': ('веб разработка','web development','разработка сайтов','интернет магазин','веб приложения'),
    'rpa': ('rpa','роботизация процессов','роботизация бизнес процессов','robotic process automation'),
    'forecast': ('прогнозирование спроса','прогноз спроса','demand forecasting','предиктивная аналитика'),
    'bim': ('bim','цифровые двойники','цифровой двойник','информационное моделирование'),
    'speech': ('speech to text','stt','распознавание речи','транскрибация','расшифровка аудио'),
}


def clean(value):
    return ' '.join(re.findall(r'[\w+#]+', matching.tag(str(value)).replace('1с','1c')))


def has(text, phrase):
    return bool(phrase and f' {phrase} ' in f' {text} ')


def concepts(text):
    return {key for key, aliases in FAMILIES.items() if any(has(text, clean(alias)) for alias in aliases)}


def values(items):
    return [str(item) for item in items or [] if isinstance(item,str) and item.strip()]


def request_topics(passport):
    skills = values(passport.get('skills'))
    # Only infer from actual problem/process, not industry alone or desired generic benefit.
    derived = concepts(clean(' '.join(str(passport.get(k) or '') for k in ('process','pain','goal'))))
    return skills, derived


def relevance(passport, fields):
    skills, derived = request_topics(passport)
    normalized = [clean(field) for field in fields if field]
    corpus = ' '.join(normalized)
    found = concepts(corpus)
    covered = [skill for skill in skills if clean(skill) not in {'','ии','ai','ит','it','автоматизация','цифровизация','разработка','программирование'} and (any(has(field,clean(skill)) for field in normalized) or concepts(clean(skill)) & found)]
    inferred = sorted(derived & found)
    return covered, inferred


def registered(passport, profiles):
    skills, derived = request_topics(passport)
    candidates = []
    for profile in profiles:
        fields = values(profile.get('skills')) + values(profile.get('products')) + values(profile.get('evidence')) + list(profile.get('verified_skill_evidence',{}))
        fields += [item.get('name','') for item in profile.get('competencies',[]) if item.get('level') != 0]
        fields += [item.get('name','') for item in profile.get('offerings',[])]
        fields += [v for item in profile.get('offerings',[]) for v in item.get('integrations',[]) if v]
        fields += [v for item in profile.get('evidence_claims',[]) for v in (item.get('title'),item.get('outcome')) if v]
        denied = {matching.tag(item['name']) for item in profile.get('competencies',[]) if item.get('level') == 0}
        # Do not let a product/case override an explicitly absent capability.
        fields = [f for f in fields if matching.tag(f) not in denied]
        covered, inferred = relevance(passport, fields)
        denied_concepts = set().union(*(concepts(clean(x)) for x in denied)) if denied else set()
        covered = [s for s in covered if matching.tag(s) not in denied and not (concepts(clean(s)) & denied_concepts)]
        inferred = [c for c in inferred if c not in denied_concepts]
        if not covered and not inferred:
            continue
        # Assess actual declared skills for mandatory requirements and budget/deadline.
        required = matching.tags(skills)
        checks = matching.eligibility(passport, profile, required)
        filters = dict(checks[0]); filters.pop('Компетенции',None)
        if 'fail' in filters.values():
            continue
        direct = matching.tags(profile.get('skills',[])) | {matching.tag(x['name']) for x in profile.get('competencies',[]) if x.get('level') != 0}
        direct -= denied
        direct_fields = list(direct)
        direct_covered, _ = relevance({'skills':skills}, direct_fields)
        # Synonyms are helpful retrieval, but a product/case or partial match needs confirmation.
        fully_declared = bool(skills) and len(covered)==len(skills) and len(direct_covered)==len(skills) and required <= direct
        filters['Компетенции'] = 'pass' if fully_declared else 'unknown'
        if not skills:
            filters['Компетенции'] = 'unknown'
        candidate = matching.assess(passport, profile, 'balanced', prepared=(filters,*checks[1:]), required=required)
        candidate.update(matched_skills=covered, matched_topics=inferred, missing_skills=[s for s in skills if s not in covered],
                         skills=profile.get('skills',[]), industries=profile.get('industries',[]), products=profile.get('products',[]),
                         offerings=[x['name'] for x in profile.get('offerings',[]) if x.get('name')],
                         match_source='registered_profile')
        coverage = len(covered)/len(skills) if skills else 0
        candidates.append((candidate,coverage,len(inferred)))
    return [c for c,_,_ in sorted(candidates,key=lambda x:(bool(x[0]['unknown']),-x[1],-x[2],-x[0]['score'],-x[0]['score_max'],x[0]['id']))]


def regional(db, passport):
    # Registry cards are public leads, never registered or verified offers.
    from sqlalchemy import select
    from app.models import RegistryCandidate
    matches=[]
    for row in db.scalars(select(RegistryCandidate).order_by(RegistryCandidate.id)):
        card = registry.public_card(row)
        covered, inferred = relevance(passport, [card.get(k) for k in ('specialization','services','description')])
        if covered or inferred:
            matches.append(({**card,'mentioned_topics':covered,'matched_topics':inferred,'match_source':'regional_registry'},len(covered),len(inferred)))
    return [card for card,_,_ in sorted(matches,key=lambda x:(-x[1],-x[2],x[0]['id']))]
