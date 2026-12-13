import json, os, socket, threading, urllib.request, urllib.error
import pytest
from scripts.launcher import Manager, make_server, child_env

@pytest.fixture
def manager(tmp_path):
    (tmp_path/'.env.example').write_text('DATABASE_URL=sqlite:///./my.db\nPOLZA_API_KEY=\nPOLZA_MODEL=old/model\nTELEGRAM_BOT_TOKEN=\n# preserved\n')
    return Manager(tmp_path)

def data(**kw):
    return dict(mode='real',port=8000,ai=True,ack=True,trace=False,telegram=False,key='test-secret-123',model='new/model') | kw

def test_save_and_preserve(manager):
    manager.save(data())
    text=(manager.root/'.env').read_text()
    assert 'POLZA_API_KEY=test-secret-123' in text and 'DATABASE_URL=sqlite:///./my.db' in text and '# preserved' in text
    assert 'test-secret-123' not in json.dumps(manager.config())
    manager.save(data(key='',trace=True))
    assert 'POLZA_API_KEY=test-secret-123' in (manager.root/'.env').read_text()
    assert manager.config()['trace']
    assert Manager(manager.root).config()['mode']=='real'
    if os.name!='nt': assert (manager.root/'.env').stat().st_mode & 0o777==0o600

def test_single_mode_and_registry_key(manager):
    manager.save(data(dadata_key='registry-key-123'))
    assert manager.config()['dadata_saved'] and 'registry-key-123' not in json.dumps(manager.config())
    assert 'DADATA_API_KEY=registry-key-123' in (manager.root/'.env').read_text()
    with pytest.raises(ValueError): manager.save(data(mode='demo'))
    manager.save(data(key='',remove_dadata_key=True))
    assert not manager.config()['dadata_saved']

def test_remove_and_disable(manager):
    manager.save(data()); manager.save(data(ai=False,key='',remove_key=True))
    assert not manager.config()['key_saved']
    assert child_env(data(ai=False))['POLZA_API_KEY']==''

def test_validation(manager):
    for value in (data(port=80),data(ack=False),data(key='hello\nDATABASE_URL=evil'),data(key='',remove_key=True),data(telegram=True)):
        with pytest.raises(ValueError): manager.save(value)
    assert not (manager.root/'.env').exists()

def test_busy_port(manager):
    with socket.socket() as s:
        s.bind(('127.0.0.1',0)); s.listen()
        with pytest.raises(ValueError,match='Порт уже занят'): manager.start(data(port=s.getsockname()[1]))
    assert not (manager.root/'.env').exists()

def test_local_http(manager):
    server,url=make_server(manager)
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    origin=url.split('/',3)[0]+'//'+url.split('/',3)[2]
    def post(path,headers):
        return opener.open(urllib.request.Request(url+path,data=json.dumps(data()).encode(),headers=headers),timeout=3)
    try:
        assert b'BizIT' in opener.open(url,timeout=3).read()
        with pytest.raises(urllib.error.HTTPError) as err: post('api/save',{'Origin':'https://example.com','X-BizIT-Launcher':'1'})
        assert err.value.code==403
        with pytest.raises(urllib.error.HTTPError) as err: opener.open(origin+'/api/config',timeout=3)
        assert err.value.code==404
        assert json.load(post('api/save',{'Origin':origin,'X-BizIT-Launcher':'1'}))['ok']
        result=json.load(opener.open(url+'api/config',timeout=3))
        assert result['key_saved'] and 'test-secret-123' not in json.dumps(result)
        assert json.load(opener.open(url+'api/status',timeout=3))['state']=='stopped'
        with pytest.raises(urllib.error.HTTPError) as err: opener.open(url+'api/demo-accounts',timeout=3)
        assert err.value.code==404
    finally: server.shutdown(); server.server_close();t.join(timeout=3)

def test_lan_default_and_persistence(manager):
    from scripts.launcher import validate
    assert manager.config()['lan'] is True
    assert validate(data())['lan'] is True
    manager.save(data(lan=False))
    assert Manager(manager.root).config()['lan'] is False
    with pytest.raises(ValueError): manager.save(data(lan='false'))
    manager.save(data(lan=True))
    assert Manager(manager.root).config()['lan'] is True


def test_lan_start_command_and_status(manager,monkeypatch):
    from scripts import launcher
    from unittest.mock import Mock, MagicMock
    process=Mock(); process.poll.return_value=None
    spawn=Mock(return_value=process)
    monkeypatch.setattr(launcher.subprocess,'Popen',spawn)
    monkeypatch.setattr(launcher,'port_available',lambda port,lan: True)
    monkeypatch.setattr(launcher,'lan_urls',lambda port:[f'http://192.168.10.2:{port}/'])
    opener=MagicMock(); opener.open.return_value.__enter__.return_value.read.return_value='{"status":"ok","version":"4.0.0","local_demo":false}'
    monkeypatch.setattr(launcher.urllib.request,'build_opener',lambda *args:opener)
    manager.start(data()); assert '--loopback' not in spawn.call_args.args[0]
    assert manager.status()['lan_urls']==['http://192.168.10.2:8000/']
    manager.proc=None
    manager.start(data(lan=False)); assert '--loopback' in spawn.call_args.args[0]
    assert manager.status()['lan_urls']==[]
    manager.proc=None


def test_lan_address_filter():
    from scripts.local_network import lan_address
    assert all(lan_address(ip) for ip in ['192.168.1.1','172.16.0.1','10.0.0.2','169.254.1.1'])
    assert not any(lan_address(ip) for ip in ['127.0.0.1','0.0.0.0','8.8.8.8','172.32.0.1','::1','bad'])
