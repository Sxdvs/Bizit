"""Start BizIT on the local loopback and open it when it is ready."""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen
import venv
import webbrowser

from app import LOCAL_WORKSPACE_ID, ROOT

HOST = '127.0.0.1'
PORT = 8001
ORIGIN = f'http://{HOST}:{PORT}'


def running_here():
    request = Request(ORIGIN + '/api/health', headers={'X-BizIT-Workspace': LOCAL_WORKSPACE_ID})
    try:
        with urlopen(request, timeout=1) as response:
            state = json.loads(response.read(8192))
    except (OSError, ValueError):
        return False
    return (isinstance(state, dict) and state.get('same_workspace') is True
            and state.get('status') == 'ok' and state.get('local_demo') is False)


def open_site():
    try:
        opened = webbrowser.open(ORIGIN)
    except (OSError, webbrowser.Error):
        opened = False
    if not opened:
        print(f'Open {ORIGIN} in your browser.', flush=True)


def main():
    if len(sys.argv) != 1:
        print('Run start.bat without arguments.', file=sys.stderr)
        return 2
    if sys.version_info[:2] not in {(3, 12), (3, 13), (3, 14)}:
        print('Use Python 3.12, 3.13 or 3.14.', file=sys.stderr)
        return 2
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((HOST, PORT))
    except OSError:
        if running_here():
            print(f'BizIT is already running at {ORIGIN}.', flush=True)
            open_site()
            return 0
        print(f'{ORIGIN} is occupied. Close the other service and run start.bat again.', file=sys.stderr)
        return 1

    os.chdir(ROOT)
    env_path = ROOT / '.env'
    if not env_path.exists():
        shutil.copyfile(ROOT / '.env.example', env_path)
        env_path.chmod(0o600)
        print('Created .env from .env.example.', flush=True)
    py = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not py.exists():
        venv.EnvBuilder(with_pip=True).create(ROOT / '.venv')
    fingerprint = hashlib.sha256((ROOT / 'requirements.txt').read_bytes()).hexdigest()
    stamp = ROOT / '.venv' / 'bizit-requirements.sha256'
    if not stamp.exists() or stamp.read_text() != fingerprint:
        subprocess.run([str(py), '-m', 'pip', 'install', '-r', 'requirements.txt'], check=True)
        stamp.write_text(fingerprint)
    env = {**os.environ, 'COOKIE_SECURE': 'false', 'APP_ENV': 'development',
           'BIZIT_LOCAL_DEMO': 'false', 'BIZIT_ROADMAP_STAGE': '0',
           'BIZIT_TELEGRAM_RUN_LOCAL': 'true', 'BIZIT_TELEGRAM_LOOPBACK_URL': ORIGIN,
           'BIZIT_LOCAL_HTTP_ORIGIN': ORIGIN}
    print(f'BizIT: {ORIGIN} | API: {ORIGIN}/docs', flush=True)
    print('Ctrl+C to stop the server.', flush=True)
    try:
        with subprocess.Popen([str(py), '-m', 'uvicorn', 'app.main:app', '--host', HOST,
                               '--port', str(PORT), '--reload', '--reload-dir', 'app'], env=env) as server:
            deadline = time.monotonic() + 15
            while server.poll() is None and time.monotonic() < deadline:
                if running_here():
                    open_site()
                    break
                time.sleep(.2)
            return server.wait()
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main())
