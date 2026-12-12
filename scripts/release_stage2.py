"""Local stage-2 release gate. Read-only with respect to Git and production; fail on skips."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('registry_zip', type=Path, help='Original BizIT_67_stage_2_company_registry.zip')
    parser.add_argument('--chromium', help='Optional installed Chromium executable')
    parser.add_argument('--output', type=Path, default=ROOT/'test-results'/'stage2-release')
    args = parser.parse_args()
    if not args.registry_zip.is_file(): parser.error('Registry ZIP does not exist')
    args.output = args.output.resolve(); args.output.mkdir(parents=True, exist_ok=True)
    # No user database or real external integrations; pytest supplies its own temporary DB.
    env = {**os.environ, 'POLZA_API_KEY':'', 'AI_SYNTHETIC_ONLY_ACK':'false', 'BIZIT_LOCAL_DEMO':'false',
           'APP_ENV':'development', 'COOKIE_SECURE':'false', 'BIZIT_TIMEWEB_WSGI':'false',
           'BIZIT_TELEGRAM_RUN_LOCAL':'false', 'TELEGRAM_BOT_TOKEN':'', 'YANDEX_CLIENT_ID':'',
           'YANDEX_CLIENT_SECRET':'', 'VK_CLIENT_ID':'', 'LEGAL_DOCUMENTS_FILE':'', 'PYTEST_ADDOPTS':''}
    for key in ('PYTEST_PLUGINS', 'BIZIT_PYTHON_WORKER'):
        env.pop(key, None)
    def run(name, *command):
        completed = subprocess.run([sys.executable,*command], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
        (args.output/f'{name}.log').write_text(completed.stdout, encoding='utf-8')
        print(completed.stdout, end='', flush=True)
        if completed.returncode:
            raise RuntimeError(f'{name} failed ({completed.returncode})')
    try:
        run('dependency-check','-c','from importlib.metadata import version; from packaging.specifiers import SpecifierSet; assert version("pypdf") in SpecifierSet(">=6,<8"); assert version("a2wsgi") in SpecifierSet(">=1.10,<2"); from pypdf import apply_configuration; import a2wsgi, playwright; print("Required imports available")')
        run('registry','-m','scripts.verify_stage2_registry',str(args.registry_zip.resolve()))
        with tempfile.TemporaryDirectory() as temp:
            xml = Path(temp)/'pytest.xml'
            run('pytest','-m','pytest','-q','-rs','--junitxml='+str(xml))
            tree = ET.parse(xml)
            cases = tree.findall('.//testcase')
            (args.output/'pytest.xml').write_bytes(xml.read_bytes())
            if len(cases) < 106 or any(case.find('skipped') is not None or case.find('failure') is not None or case.find('error') is not None for case in cases):
                raise RuntimeError(f'Incomplete suite: {len(cases)} cases, expected at least 106, no skips/errors/failures')
        run('browser','-m','scripts.check_stage2_browser','--transport','http','--screenshots',str(args.output/'screens'),*(['--chromium',args.chromium] if args.chromium else []))
    except (RuntimeError, OSError, ET.ParseError) as error:
        print('RELEASE GATE: BLOCKED —', error, flush=True)
        return 1
    print('RELEASE GATE: PASS — stage 2 local code only; no Git publishing or production deployment.', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
