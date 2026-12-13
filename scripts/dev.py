"""Local-first launcher. LAN by default; no Docker, no paid calls on startup."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import secrets
import subprocess
import sys
import venv
from scripts.local_network import lan_urls

ROOT = Path(__file__).resolve().parents[1]

def main():
    version = (ROOT / 'VERSION').read_text(encoding='ascii').strip()
    parser = argparse.ArgumentParser(description=f'BizIT {version} local development')
    parser.add_argument('--hackathon','--demo',dest='demo',action='store_true',help='Isolated synthetic database, normal login and UI')
    parser.add_argument('--hackathon-ai','--demo-ai',dest='demo_ai',action='store_true',help='Enable real API for isolated synthetic inputs')
    parser.add_argument('--test', action='store_true', help='Run offline tests instead of server')
    parser.add_argument('--setup', action='store_true', help='Install dependencies only')
    parser.add_argument('--init-env', action='store_true', help='Create .env only, without installing dependencies')
    parser.add_argument('--managed', action='store_true', help='Run under launcher without auto-reload')
    parser.add_argument('--loopback', action='store_true', help='Only this computer (disable LAN access)')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if sys.version_info[:2] not in {(3, 12), (3, 13), (3, 14)}:
        parser.error('Use Python 3.12, 3.13 or 3.14')
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be 1024–65535')
    if args.demo_ai and not args.demo: parser.error('--demo-ai requires --demo')
    if sum((args.demo, args.test, args.setup, args.init_env)) > 1:
        parser.error('Choose at most one mode')
    os.chdir(ROOT)
    local = ROOT / '.local'
    local.mkdir(exist_ok=True, mode=0o700)
    env_path = ROOT / '.env'
    if not env_path.exists():
        shutil.copyfile(ROOT / '.env.example', env_path)
        env_path.chmod(0o600)
        print('Created .env from .env.example; no API key required for demo.')
    print(f'Local settings: {env_path}', flush=True)
    if args.init_env:
        print('Set POLZA_API_KEY and AI_SYNTHETIC_ONLY_ACK=true for synthetic AI tests. Existing .env is preserved.')
        return 0
    py = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not py.exists():
        venv.EnvBuilder(with_pip=True).create(ROOT / '.venv')
    base = ROOT / 'requirements.txt'
    requirements = [base, ROOT / 'requirements-test.txt'] if args.test else [base]
    stamp = ROOT / '.venv' / ('bizit-test-requirements.sha256' if args.test else 'bizit-requirements.sha256')
    fingerprint = hashlib.sha256(b'\0'.join(file.read_bytes() for file in requirements)).hexdigest()
    if not stamp.exists() or stamp.read_text() != fingerprint:
        pip = [str(py), '-m', 'pip', 'install']
        for file in requirements:
            pip.extend(('-r', str(file)))
        subprocess.run(pip, check=True)
        stamp.write_text(fingerprint)
        if args.test:
            (ROOT / '.venv' / 'bizit-requirements.sha256').write_text(hashlib.sha256(base.read_bytes()).hexdigest())
    if args.setup:
        return 0
    env = os.environ.copy()
    env['COOKIE_SECURE'] = 'false'
    env['APP_ENV'] = 'development'
    if args.demo:
        env.update(DATABASE_URL='sqlite:///' + (local / 'demo.db').as_posix(), BIZIT_LOCAL_DEMO='true', BIZIT_DEMO_AI=str(args.demo_ai).lower())
        env['BIZIT_DEMO_LOGIN_TOKEN'] = ''
        if not args.demo_ai:
            env.update(POLZA_API_KEY='', AI_SYNTHETIC_ONLY_ACK='false', BIZIT_AI_TRACE='false')
        for key in ('TELEGRAM_BOT_TOKEN','SMTP_HOST','SMTP_USERNAME','SMTP_PASSWORD','YANDEX_CLIENT_ID','YANDEX_CLIENT_SECRET','VK_CLIENT_ID','SETTLEMENT_OPERATOR_EMAILS','SETTLEMENT_CHECKOUT_HOSTS','EVIDENCE_REVIEWER_EMAILS','DADATA_API_KEY'):
            env[key]=''
        env['BIZIT_TIMEWEB_WSGI']='false'
        subprocess.run([str(py), '-m', 'scripts.seed_demo'], env=env, check=True)
    else:
        env['BIZIT_LOCAL_DEMO'] = 'false'
        env['BIZIT_DEMO_LOGIN_TOKEN'] = ''
        env['BIZIT_DEMO_AI'] = 'false'
    if args.test:
        return subprocess.call([str(py), '-m', 'pytest', '-q'], env=env)
    env['BIZIT_TELEGRAM_RUN_LOCAL'] = 'false' if args.demo else 'true'
    env['BIZIT_TELEGRAM_LOOPBACK_URL'] = f'http://127.0.0.1:{args.port}'
    print(f'BizIT {version}: http://127.0.0.1:{args.port} | API: http://127.0.0.1:{args.port}/docs', flush=True)
    if args.demo:
        print('Учебная база: обычный вход по паролю из .local/demo-accounts.json',flush=True)
    if not args.loopback:
        print('LAN (trusted network only): '+(', '.join(lan_urls(args.port)) or 'IPv4 address not detected'), flush=True)
    print('Ctrl+C to stop; Python auto-reloads, refresh browser for UI changes.', flush=True)
    try:
        command = [str(py), '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1' if args.loopback else '0.0.0.0', '--port', str(args.port), '--no-proxy-headers']
        if not args.managed:
            command += ['--reload', '--reload-dir', 'app']
        if args.managed and os.name != 'nt':
            os.execve(str(py), command, env)
        return subprocess.call(command, env=env)
    except KeyboardInterrupt:
        return 0

if __name__ == '__main__':
    sys.exit(main())
