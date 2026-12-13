import json
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.schemas import TestableHypothesis as HypothesisSchema
from test_core import H,create
from test_assistant import mock_http,chat_response


def test_quick_hypotheses_saved_without_selection(monkeypatch):
    item={'title':'OCR','expected_effect':'Меньше ручного ввода','test_method':'Проверить накладные','success_threshold':'Ошибок меньше','relevance':'high','relevance_reason':'Прямая связь с проблемой; данные уточнить'}
    low={**item,'title':'Смена ERP','relevance':'low','relevance_reason':'Избыточно для задачи'}
    def upstream(req):
        body=json.loads(req.content);assert 'relevance_reason' in body['messages'][0]['content']
        return chat_response(reply='Готово',passport={'industry':'Торговля','process':'Ввод','pain':'Ручной ввод','goal':'Быстрее','skills':['OCR'],'budget_rub':100000,'deadline_days':14,'constraints':'1С','testable_hypotheses':[low,item],'selected_hypothesis':1})
    mock_http(monkeypatch,upstream)
    with TestClient(app) as c:
        create(c,'customer');chat=c.post('/api/chats?quick=true',headers=H).json();base='/api/chats/'+chat['id']
        r=c.post(base+'/messages',headers=H,json={'text':'Склад, ввод накладных в 1С, 100000 рублей, 14 дней'});assert r.is_success,r.text
        state=c.get(base+'/state').json();p=state['project']['passport'];assert p['selected_hypothesis'] is None
        assert [x['relevance'] for x in p['testable_hypotheses']]==['low','high']
        assert state['chat']['context']['interview']['outcome']=='recommendation'
    with pytest.raises(ValueError): HypothesisSchema.model_validate({**item,'relevance_reason':None})
