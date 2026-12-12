import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select

from app.models import RegistryCandidate

REGISTRY_PATH = Path(__file__).resolve().parents[2] / 'data' / 'registry.json'


def tokens(text):
    return {'1c' if value == '1с' else value for value in re.findall(r'[\w+#]+', text.casefold().replace('ё', 'е'))}


def import_catalog(db):
    cards = json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
    if len({card['id'] for card in cards}) != len(cards):
        raise ValueError('Duplicate regional registry ID')
    current = {row.id: row for row in db.scalars(select(RegistryCandidate))}
    for card in cards:
        row = current.get(card['id'])
        if row is None:
            db.add(RegistryCandidate(id=card['id'], card=card))
        elif row.card != card:
            row.card = card
    db.commit()


def public_card(record):
    card = record.card
    sources = set()
    for raw in card.get('sources', []):
        url = raw.split('](', 1)[0]
        if urlsplit(url).scheme in ('https', 'http') and urlsplit(url).hostname:
            sources.add(url)
    return {
        **{field: card.get(field) for field in ('id', 'name', 'region', 'description', 'specialization', 'services', 'inn')},
        'sources': sorted(sources),
        'source_files': sorted({entry['file'] for entry in card.get('source_cards', [])}),
        'registered': False,
        'verification': 'unverified',
        'price_min_rub': None,
        'available_days': None,
    }


def search(db, query='', passport=None):
    query_tokens = tokens(query)
    exact_id = query.strip().upper() if re.fullmatch(r'KUB-(?:SEC-)?\d+', query.strip(), re.IGNORECASE) else None
    passport = passport or {}
    topics = list(passport.get('skills', []))
    topics.extend(r['capability'] for r in passport.get('requirements', []) if r.get('capability'))
    matches = []
    for row in db.scalars(select(RegistryCandidate).order_by(RegistryCandidate.id)):
        if exact_id and row.id != exact_id:
            continue
        card = public_card(row)
        text = ' '.join(card[field] or '' for field in ('name', 'region', 'specialization', 'services', 'description', 'inn'))
        terms = tokens(text + ' ' + card['id'])
        if not query_tokens <= terms:
            continue
        overlap = [topic for topic in topics if tokens(topic) and tokens(topic) <= terms]
        if passport and not overlap:
            continue
        matches.append((len(set(overlap)), {**card, 'mentioned_topics': sorted(set(overlap))}))
    return [card for _, card in sorted(matches, key=lambda match: (-match[0], match[1]['id']))]


def passport_source_gaps(db, passport):
    """Exact (KUB-ID, source URL) membership; not independent verification of claims."""
    errors = []
    for hypothesis in passport.get('hypotheses', []):
        if not isinstance(hypothesis, dict):
            continue  # Historical text hypotheses never count as a stage-2 source.
        for ref in hypothesis.get('source_refs', []):
            ident = ref['company_id']
            record = db.get(RegistryCandidate, ident)
            if record is None or ref['url'] not in public_card(record)['sources']:
                errors.append(f"{hypothesis['id']}: источник не найден в карточке {ident}")
    return errors


def passport_context(db, passport, message, limit=8):
    """Small set of public claims, never offers, prices, verification or ratings."""
    explicit = set(re.findall(r'KUB-(?:SEC-)?[0-9]{3}', message.upper()))
    for h in passport.get('hypotheses', []):
        if isinstance(h,dict):
            explicit.update(r['company_id'] for r in h.get('source_refs', []))
    skills = list(passport.get('skills', []))
    skills += [r['capability'] for r in passport.get('requirements', []) if r.get('capability')]
    query = tokens(' '.join([message, *(passport.get(field) or '' for field in ('process','pain','goal','data'))]))
    common = {'компания','бизнес','работа','данные','система','системы','решение','решения','задача','нужно','можно'}
    query = {word for word in query if len(word) >= 5 and word not in common}
    results = []
    for record in db.scalars(select(RegistryCandidate).order_by(RegistryCandidate.id)):
        card = public_card(record)
        terms = tokens(' '.join(card[field] or '' for field in ('name','specialization','services','description')))
        skill_matches = sum(bool(tokens(skill)) and tokens(skill) <= terms for skill in skills)
        overlap = len(query & terms)
        if record.id in explicit or skill_matches or overlap:
            results.append((record.id in explicit, skill_matches, overlap, card))
    results.sort(key=lambda item: (-item[0],-item[1],-item[2],item[3]['id']))
    return [{**{k:card[k] for k in ('id','name','specialization','services','sources')},
             'basis':'public_registry_claim_unverified'} for _,_,_,card in results[:limit]]
