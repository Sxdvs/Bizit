"""Local control panel. Standard library only, no API requests or dependencies until Start."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from scripts.local_network import lan_urls
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = 'deepseek/deepseek-v4.1-flash'
UI = Path(__file__).with_name('launcher_ui')
ENV_LINE = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$')


def atomic_private(path, data):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.'+path.name+'.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            if hasattr(os, 'fchmod'): os.fchmod(f.fileno(), 0o600)
            f.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def env_text(root):
    path = root / '.env'
    return (path if path.exists() else root / '.env.example').read_text(encoding='utf-8')


def env_values(text):
    values = {}
    for line in text.splitlines():
        match = ENV_LINE.match(line)
        if match:
            key, raw = match.groups()
            raw = raw.strip()
            if raw[:1] in ('"', "'"):
                quote = raw[0]
                end = raw.find(quote, 1)
                raw = raw[1:end] if end >= 0 else ''
            else:
                raw = re.split(r'\s+#', raw, maxsplit=1)[0].strip()
            values[key] = raw
    return values


def update_env(root, changes):
    text = env_text(root)
    # Only managed single-line values are updated; refuse ambiguous multiline managed entries.
    output, seen = [], set()
    for line in text.splitlines(keepends=True):
        m = ENV_LINE.match(line.rstrip('\r\n'))
        if m and m[1] in changes:
            raw = m[2].strip()
            if raw[:1] in ('"', "'") and raw.find(raw[0], 1) < 0:
                raise ValueError('Многострочная настройка .env: отредактируйте её вручную.')
            if m[1] not in seen:
                output.append(f'{m[1]}={changes[m[1]]}\n')
                seen.add(m[1])
        else:
            output.append(line)
    result = ''.join(output)
    if result and not result.endswith('\n'): result += '\n'
    result += ''.join(f'{key}={value}\n' for key, value in changes.items() if key not in seen)
    atomic_private(root / '.env', result)


def validate(data):
    if not isinstance(data, dict): raise ValueError('Некорректные настройки.')
    mode, port = data.get('mode'), data.get('port')
    if mode != 'real': raise ValueError('Выберите режим.')
    if type(port) is not int or not 1024 <= port <= 65535: raise ValueError('Порт: от 1024 до 65535.')
    for name in ('ai','ack','trace','telegram','remove_key'):
        if type(data.get(name, False)) is not bool: raise ValueError('Некорректный переключатель.')
    if type(data.get('lan', True)) is not bool: raise ValueError('Некорректная настройка сети.')
    key, model = data.get('key', ''), data.get('model', DEFAULT_MODEL)
    dadata = data.get('dadata_key','')
    if not isinstance(dadata,str) or (dadata and not re.fullmatch(r'[A-Za-z0-9._~+/=\-]{1,512}',dadata)) or type(data.get('remove_dadata_key',False)) is not bool or (dadata and data.get('remove_dadata_key')): raise ValueError('Некорректный ключ DaData.')
    if not isinstance(key, str) or (key and not re.fullmatch(r'[A-Za-z0-9._~+/=\-]{1,512}', key)):
        raise ValueError('API-ключ должен быть одной строкой без пробелов и кавычек.')
    if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9._:/\-]{1,200}', model):
        raise ValueError('Некорректное имя модели.')
    if key and data.get('remove_key'): raise ValueError('Нельзя одновременно заменить и удалить ключ.')
    if data.get('ai') and not data.get('ack'):
        raise ValueError('Для ИИ подтвердите использование только синтетических/обезличенных данных.')
    return dict(mode=mode, port=port, lan=data.get("lan",True), key=key, model=model, dadata_key=dadata, remove_dadata_key=data.get("remove_dadata_key",False), **{k: data.get(k,False) for k in ('ai','ack','trace','telegram','remove_key')})


def port_available(port, lan=True):
    # macOS allows a wildcard bind alongside a loopback listener with SO_REUSEADDR.
    if lan and not port_available(port, lan=False):
        return False
    with socket.socket() as s:
        if os.name == 'nt':
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try: s.bind(('0.0.0.0' if lan else '127.0.0.1',port)); return True
        except OSError: return False


def child_env(settings):
    env = os.environ.copy()
    # The local file, not stale inherited values, controls these managed options.
    for name in ('POLZA_API_KEY','POLZA_MODEL','AI_SYNTHETIC_ONLY_ACK','BIZIT_AI_TRACE','DADATA_API_KEY'):
        env.pop(name, None)
    if not settings['ai']:
        env.update(POLZA_API_KEY='', AI_SYNTHETIC_ONLY_ACK='false', BIZIT_AI_TRACE='false')
    if settings['mode']=='demo' or not settings['telegram']:
        env['TELEGRAM_BOT_TOKEN']=''
    return env


class Manager:
    def __init__(self, root=ROOT):
        self.root = root
        self.local = root / '.local'
        self.local.mkdir(exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.proc = None
        self.started = None
        self.active = None
        self.failure = ''
        self.ready = False
        self.settings_path = self.local / 'launcher.json'
        self.settings = {'mode':'real','port':8000,'ai':False,'telegram':False,'lan':True}
        try:
            stored = json.loads(self.settings_path.read_text())
            if stored.get('mode') == 'real' and type(stored.get('port')) is int and 1024 <= stored['port'] <= 65535:
                self.settings.update({k:stored[k] for k in self.settings if k in stored and (k in ('mode','port') or type(stored[k]) is bool)})
        except (OSError,ValueError,TypeError,AttributeError): pass
        self.logpath = self.local / 'launcher-server.log'

    def config(self):
        with self.lock:
            vals = env_values(env_text(self.root))
            model = vals.get('POLZA_MODEL') or DEFAULT_MODEL
            if not re.fullmatch(r'[A-Za-z0-9._:/\-]{1,200}',model): model = DEFAULT_MODEL
            return {**self.settings,'key_saved':bool(vals.get('POLZA_API_KEY')), 'model':model,
                    'ack':vals.get('AI_SYNTHETIC_ONLY_ACK','').lower()=='true', 'trace':vals.get('BIZIT_AI_TRACE','').lower()=='true',
                    'telegram_configured':bool(vals.get('TELEGRAM_BOT_TOKEN')), 'dadata_saved':bool(vals.get('DADATA_API_KEY')),
                    'smtp_configured':bool(vals.get('SMTP_HOST') and vals.get('SMTP_FROM') and (vals.get('SMTP_MODE') or 'ssl') in ('ssl','starttls') and bool(vals.get('SMTP_USERNAME')) == bool(vals.get('SMTP_PASSWORD')))}

    def save(self, data):
        with self.lock:
            if self.proc is not None and self.proc.poll() is None: raise ValueError('Сначала остановите сервер.')
            s = validate(data)
            existing = env_values(env_text(self.root))
            if s['ai'] and (s['remove_key'] or not (s['key'] or existing.get('POLZA_API_KEY'))):
                raise ValueError('Добавьте ключ Polza AI или выключите ИИ.')
            if s['mode']=='real' and s['telegram'] and not existing.get('TELEGRAM_BOT_TOKEN'):
                raise ValueError('Сначала настройте TELEGRAM_BOT_TOKEN в .env.')
            changes = {'POLZA_MODEL':s['model'],'AI_SYNTHETIC_ONLY_ACK':str(s['ai'] and s['ack']).lower(),
                       'BIZIT_AI_TRACE':str(s['ai'] and s['trace']).lower()}
            if s['key'] or s['remove_key']: changes['POLZA_API_KEY']=s['key']
            if s['dadata_key'] or s['remove_dadata_key']: changes['DADATA_API_KEY']=s['dadata_key']
            update_env(self.root,changes)
            self.settings = {k:s[k] for k in ('mode','port','ai','telegram','lan')}
            atomic_private(self.settings_path,json.dumps(self.settings,ensure_ascii=False))
            return s

    def start(self,data):
        with self.lock:
            s = validate(data)
            if self.proc is not None and self.proc.poll() is None: raise ValueError('Сервер уже запущен.')
            if not port_available(s['port'],s['lan']): raise ValueError('Порт уже занят. Выберите другой или остановите прежний сервер.')
            self.save(data)
            cmd = [sys.executable,'-m','scripts.dev','--managed','--port',str(s['port'])]
            if not s['lan']: cmd.append('--loopback')
            env = child_env(s)
            env['BIZIT_DEMO_LOGIN_TOKEN'] = ''
            options = {'start_new_session':True} if os.name!='nt' else {'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP}
            flags = os.O_WRONLY|os.O_CREAT|os.O_TRUNC|getattr(os,'O_NOFOLLOW',0)
            fd = os.open(self.logpath,flags,0o600)
            with os.fdopen(fd,'w',encoding='utf-8') as log:
                if hasattr(os,'fchmod'): os.fchmod(log.fileno(),0o600)
                self.proc = subprocess.Popen(cmd,cwd=self.root,env=env,stdout=log,stderr=subprocess.STDOUT,**options)
            self.started = time.monotonic()
            self.active = {'mode':s['mode'],'port':s['port'],'ai':s['ai'],'lan':s['lan']}
            self.failure = ''
            self.ready = False

    def stop(self):
        with self.lock:
            p = self.proc
            if p is not None and p.poll() is None:
                try:
                    if os.name=='nt': subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
                    else: os.killpg(p.pid,signal.SIGTERM)
                    p.wait(timeout=8)
                except (OSError,subprocess.TimeoutExpired):
                    if p.poll() is None:
                        if os.name!='nt':
                            try: os.killpg(p.pid,signal.SIGKILL)
                            except ProcessLookupError: pass
                        else: p.kill()
                        p.wait(timeout=5)
            self.proc = None
            self.active = None
            self.ready = False
            self.failure = ''

    def status(self):
        with self.lock:
            if self.proc is None: return {'state':'stopped'}
            code = self.proc.poll()
            if code is not None:
                return {'state':'failed','message':f'Сервер завершился (код {code}). Подробности: .local/launcher-server.log'}
            active = self.active
            base = f"http://127.0.0.1:{active['port']}"
            try:
                # No proxies, no credentials. Check actual app identity and mode.
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(base+'/api/health',timeout=.4) as response:
                    health = json.load(response)
                if health.get('status')=='ok' and health.get('version')=='4.0.0' and health.get('local_demo') is (active['mode']=='demo') and self.proc.poll() is None:
                    self.ready = True
                    return {'state':'ready','url':base+'/', 'lan':active['lan'], 'lan_urls':lan_urls(active['port']) if active['lan'] else [], 'mode':active['mode'], 'ai_configured':bool(health.get('ai_configured')), 'telegram_enabled':bool(health.get('telegram_enabled')), 'password_reset':bool(health.get('password_reset'))}
            except (OSError,ValueError,TypeError,AttributeError): pass
            return {'state':'starting','message':'Сервер пока недоступен. При первом запуске устанавливаются зависимости.' if not self.ready else 'Сервер перестал отвечать. Проверьте журнал или перезапустите.'}


def make_server(manager):
    token = secrets.token_urlsafe(32)
    prefix = '/'+token+'/'
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,code,body,content_type='application/json; charset=utf-8'):
            if not isinstance(body,bytes): body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type',content_type)
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers(); self.wfile.write(body)
        def allowed(self):
            return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}' and self.path.startswith(prefix)
        def do_GET(self):
            if not self.allowed(): return self.reply(404,{'error':'Not found'})
            route=self.path[len(prefix):]
            assets={'':('index.html','text/html'), 'ui.css':('ui.css','text/css'), 'ui.js':('ui.js','text/javascript'), 'logo.svg':('logo.svg','image/svg+xml')}
            if route in assets:
                name,ct=assets[route]; return self.reply(200,(UI/name).read_bytes(),ct+'; charset=utf-8')
            if route=='api/config': return self.reply(200,manager.config())
            if route=='api/status': return self.reply(200,manager.status())
            return self.reply(404,{'error':'Not found'})
        def do_POST(self):
            if not self.allowed(): return self.reply(404,{'error':'Not found'})
            if self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}' or self.headers.get('X-BizIT-Launcher')!='1':
                return self.reply(403,{'error':'Запрос отклонён.'})
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=8192: raise ValueError('Некорректный размер запроса.')
                data=json.loads(self.rfile.read(size))
                route=self.path[len(prefix):]
                if route=='api/start': manager.start(data)
                elif route=='api/save': manager.save(data)
                elif route=='api/stop': manager.stop()
                elif route=='api/exit':
                    manager.stop(); self.reply(200,{'ok':True}); threading.Thread(target=self.server.shutdown,daemon=True).start(); return
                else: return self.reply(404,{'error':'Not found'})
                self.reply(200,{'ok':True})
            except ValueError as exc: self.reply(400,{'error':str(exc) if not isinstance(exc,json.JSONDecodeError) else 'Некорректный JSON.'})
            except (OSError,subprocess.SubprocessError): self.reply(500,{'error':'Не удалось выполнить операцию. Проверьте доступ к папке и журнал .local/launcher-server.log.'})
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.daemon_threads=True
    return server, f'http://127.0.0.1:{server.server_port}{prefix}'


def main():
    parser=argparse.ArgumentParser(description='BizIT local control panel')
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    manager=Manager()
    server,url=make_server(manager)
    print('BizIT 4.0 — панель запуска: '+url,flush=True)
    print('Оставьте это окно открытым. Ctrl+C завершает панель и сервер.',flush=True)
    if not args.no_browser: threading.Thread(target=webbrowser.open,args=(url,),daemon=True).start()
    def on_signal(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,on_signal)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: manager.stop(); server.server_close()

if __name__=='__main__': main()
