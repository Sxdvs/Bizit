from fastapi.testclient import TestClient
from app.main import app
from app import config
from app.services import company_info as ci, provider_site
from test_core import H,create
import pytest
from io import BytesIO
from PIL import Image


def test_inn():
    assert ci.valid_inn('7707083893') and ci.valid_inn('500100732259')
    assert not ci.valid_inn('7707083894') and not ci.valid_inn('0000000000') and not ci.valid_inn('123')


def test_metadata_footer_and_icon(monkeypatch):
    html='''<html><head><title>Страница</title><meta name="description" content="Автоматизация документов"><link rel="icon" href="/icon.png"></head><body><header><span itemprop="name">Тестовая компания</span></header><main>ИНН 500100732259</main><footer>ООО «Тест» ИНН: 7707083893 ОГРН 1027700132195<script>ИНН 500100732259</script></footer></body></html>'''
    png=BytesIO();Image.new('RGB',(16,16),'red').save(png,format='PNG')
    def fetch(url,*args):
        if url.endswith('icon.png'): return url,'image/png',png.getvalue()
        return url,'text/html',html.encode()
    monkeypatch.setattr(provider_site,'fetch',fetch)
    result,logo=ci.website('https://example.test/')
    assert result['company']=='Тестовая компания' and result['inn']=='7707083893' and result['description']=='Автоматизация документов' and result['ogrn']=='1027700132195'
    assert result['legal_name']=='ООО «Тест»' and logo

@pytest.mark.parametrize('role',['customer','provider'])
def test_preview_save_and_isolation(monkeypatch,role):
    monkeypatch.setattr(config,'DADATA_API_KEY','mock')
    monkeypatch.setattr(ci,'dadata',lambda inn:{'inn':inn,'company':'ООО Тест','ogrn':'1027700132195'})
    monkeypatch.setattr(ci,'website',lambda url:({'website_url':url,'company':'Сайт','description':'Решения OCR'},None))
    with TestClient(app) as c,TestClient(app) as other:
        create(c,role);create(other,role)
        q=c.post('/api/me/company/preview',headers=H,json={'inn':'7707083893','website_url':'https://example.test/'})
        assert q.status_code==200,q.text
        d=q.json();assert d['details']['company']=='ООО Тест' and d['sources']['company']=='DaData'
        assert other.put('/api/me/company',headers=H,json={'details':d['details'],'revision':d['revision']}).status_code==409
        assert c.get('/api/me/company').json()['details']=={}
        r=c.put('/api/me/company',headers=H,json={'details':d['details'],'revision':d['revision']});assert r.status_code==200,r.text
        assert r.json()['user']['profile']['company']=='ООО Тест'
        assert c.get('/api/me/company').json()['sources']['description'].startswith('Сайт:')
        assert c.put('/api/me/company',headers=H,json={'details':d['details'],'revision':d['revision']}).status_code==409
        assert other.get('/api/me/company').json()['details']=={}
        assert c.put('/api/me/role',headers=H,json={'role':'customer' if role=='provider' else 'provider'}).is_success
        assert c.get('/api/me/company').json()['details']=={}
        assert c.post('/api/me/company/preview',headers=H,json={'inn':'7707083894'}).status_code==422
        assert c.get('/demo').status_code==404 and c.post('/api/demo/login',headers=H,json={}).status_code==404


def test_mismatch_and_no_key(monkeypatch):
    monkeypatch.setattr(config,'DADATA_API_KEY','')
    monkeypatch.setattr(ci,'website',lambda url:({'website_url':url,'company':'Другой','inn':'500100732259'},b'fake'))
    with TestClient(app) as c:
        create(c,'customer'); r=c.post('/api/me/company/preview',headers=H,json={'inn':'7707083893','website_url':'https://example.test/'})
        assert r.is_success and 'company' not in r.json()['details'] and not r.json()['logo_url'] and r.json()['warnings']


def test_private_address_block(monkeypatch):
    with pytest.raises(provider_site.SiteError):provider_site.destination('http://example.test/')
    with pytest.raises(provider_site.SiteError):provider_site.public_address('127.0.0.1')
    with pytest.raises(provider_site.SiteError):provider_site.public_address('169.254.169.254')


def test_dadata_http_contract(monkeypatch):
    import httpx,json
    monkeypatch.setattr(config,'DADATA_API_KEY','fake-registry-token')
    def handler(req):
        assert req.url.host=='suggestions.dadata.ru' and req.url.path.endswith('/findById/party')
        assert req.headers['Authorization']=='Token fake-registry-token'
        assert json.loads(req.content)['query']=='7707083893'
        return httpx.Response(200,json={'suggestions':[{'value':'Филиал','data':{'inn':'7707083893','branch_type':'BRANCH'}},{'value':'Головная','data':{'inn':'7707083893','branch_type':'MAIN','name':{'short_with_opf':'ООО Тест','full_with_opf':'Общество Тест'},'ogrn':'1027700132195','address':{'value':'Тестовый адрес'},'okved':'62.01','state':{'status':'ACTIVE'}}}]})
    original=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    info=ci.dadata('7707083893')
    assert info['company']=='ООО Тест' and info['okved']=='62.01' and info['status']=='ACTIVE'
