import copy
import pytest
from pydantic import ValidationError
from app.schemas import Passport, AIResponse, HypothesisConfirmation, normalize_legacy_passport
from app.services.assessment import passport_gaps
from app.services.interview import advance
from stage2_support import invoice_fixture


def test_stage2_demo_is_complete_and_not_measured():
    p = Passport.model_validate(invoice_fixture()).model_dump()
    assert not passport_gaps(p)
    assert {h['id'] for h in p['hypotheses']} == {'H1','H2','H3','H4'}
    assert all(h['probability'] is None and h['cost_rub'] is None and h['duration_days'] is None for h in p['hypotheses'])
    assert all(m['baseline'] is None and m['target_origin']=='proposed' for m in p['metrics'])
    assert p['decision'] is None


@pytest.mark.parametrize('change', ['five','duplicate','probability','cost','missing','legacy','decision'])
def test_stage2_ai_invalid_contract(change):
    p = invoice_fixture()
    h = p['hypotheses']
    if change == 'five': h.append(copy.deepcopy(h[0]))
    elif change == 'duplicate': h[1]['action'] = h[0]['action']
    elif change == 'probability': h[0]['probability'] = 85
    elif change == 'cost': h[0].update(cost_rub=100,estimate_basis='guess')
    elif change == 'missing': h[0]['falsification'] = None
    elif change == 'legacy': p['hypotheses'] = ['old text']
    elif change == 'decision': p['decision'] = dict(hypothesis_id='H1',version=1,confirmed_at='today',confirmed_by='AI')
    with pytest.raises(ValidationError): AIResponse.model_validate({'reply':'draft','passport':p})


@pytest.mark.parametrize('ack', [False,1,'true',None])
def test_stage2_ack_strict(ack):
    with pytest.raises(ValidationError): HypothesisConfirmation.model_validate({'hypothesis_id':'H1','acknowledged':ack})


def test_stage2_interview_four_questions_and_unanswered_draft():
    state={}; questions=[]
    for _ in range(4):
        state, text, report = advance({}, {}, state, 'ignored?')
        assert not report and text.count('?')==1
        questions.append(text)
    assert len(set(questions))==4
    state,text,report=advance({}, {}, state,'ignored?')
    assert report and state['outcome']=='review' and len(state['asked'])==4
    assert 'Черновик' in text


def test_stage2_known_values_and_legacy():
    p=invoice_fixture(); p['budget_rub']=0
    state,text,report=advance(p,{}, {},'draft')
    assert report and state['outcome']=='ready' and not state.get('asked')
    old=normalize_legacy_passport({'hypotheses':['old suggestion']})
    assert old['legacy_hypotheses']==['old suggestion'] and old['hypotheses']==[]
    assert passport_gaps(old)
