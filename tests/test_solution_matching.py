from app.services import solution_matching as sm
from app import models
from app.db import SessionLocal, Base, engine
from app.services import registry


def profile(id='p', **kw):
    return {**dict(id=id,company=id,skills=[],price_min_rub=10000,available_days=1,delivery_days=5),**kw}


def test_solution_retrieval_from_products_cases_and_aliases():
    p={'skills':['OCR','1С'],'process':'Ввод накладных','budget_rub':20000,'deadline_days':14}
    candidates=sm.registered(p,[profile('unrelated',skills=['Python']),profile('case',offerings=[{'name':'Распознавание документов','integrations':['1С']}],evidence_claims=[{'title':'Интеграция с 1С'}]),profile('exact',skills=['OCR','1С'])])
    assert [c['id'] for c in candidates]==['exact','case']
    assert not candidates[0]['unknown']
    assert candidates[1]['unknown'] and set(candidates[1]['matched_skills'])=={'OCR','1С'}


def test_price_deadline_and_explicit_level_zero_not_relaxed():
    p={'skills':['OCR'],'process':'Ввод накладных','budget_rub':20000,'deadline_days':14}
    assert sm.registered(p,[profile('expensive',skills=['OCR'],price_min_rub=20001),profile('late',skills=['OCR'],delivery_days=15),profile('denied',skills=['OCR'],competencies=[{'name':'OCR','level':0}],products=['Распознавание документов'])])==[]


def test_no_constraints_only_or_industry_only_match():
    p={'skills':['Редкая специальность'],'industry':'Торговля','constraints':'1С'}
    assert sm.registered(p,[profile(skills=['1С'],industries=['Торговля'])])==[]


def test_registry_has_actual_vision_candidates_and_no_invented_price():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        registry.import_catalog(db)
        candidates=sm.regional(db,{'skills':['computer vision'],'process':'Контроль качества по видео'})
        assert candidates and any(c['name']=='АТИСС-АйТи' for c in candidates)
        assert all(not c['registered'] and c['price_min_rub'] is None for c in candidates)


def test_generic_technology_label_does_not_establish_relevance():
    assert sm.registered({'skills':['ИИ'],'process':'Улучшение бизнеса'},[profile(skills=['ИИ'])])==[]
