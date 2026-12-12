import os
import re
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()
TIMEWEB_WSGI = os.getenv('BIZIT_TIMEWEB_WSGI', '').lower() == 'true'
TIMEWEB_DATA = Path(__file__).resolve().parents[1] / '.timeweb-data'
DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///' + (TIMEWEB_DATA/'bizit.db').as_posix()
                         if TIMEWEB_WSGI else 'sqlite:///./bizit.db')
PYTHON_WORKER = os.getenv('BIZIT_PYTHON_WORKER', '')
COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'false').lower() == 'true'
POLZA_BASE_URL = os.getenv('POLZA_BASE_URL', 'https://polza.ai/api/v1').rstrip('/')
POLZA_MODEL = os.getenv('POLZA_MODEL', 'deepseek/deepseek-v4.1-flash')
POLZA_OCR_MODEL = os.getenv('POLZA_OCR_MODEL', 'openai/gpt-4o')
POLZA_TRANSCRIPTION_MODEL = os.getenv('POLZA_TRANSCRIPTION_MODEL', 'openai/whisper-large-v3-turbo')
POLZA_API_KEY = os.getenv('POLZA_API_KEY', '')
AI_SYNTHETIC_ONLY_ACK = os.getenv('AI_SYNTHETIC_ONLY_ACK', 'false').lower() == 'true'
POLZA_PROVIDER_ORDER = [x.strip() for x in os.getenv('POLZA_PROVIDER_ORDER', '').split(',') if x.strip()]
EVIDENCE_REVIEWER_EMAILS = frozenset(
    email.strip().casefold() for email in os.getenv('EVIDENCE_REVIEWER_EMAILS', '').split(',') if email.strip()
)
BIZIT_LOCAL_DEMO = os.getenv('BIZIT_LOCAL_DEMO', 'false').lower() == 'true'
_roadmap_stage = os.getenv('BIZIT_ROADMAP_STAGE', '0')
BIZIT_ROADMAP_STAGE = int(_roadmap_stage) if _roadmap_stage in {'4', '5', '6', '7'} else 0
BIZIT_MOCK_SECRET = os.getenv('BIZIT_MOCK_SECRET', '')
BIZIT_DISPUTE_REVIEWERS = frozenset(
    email.strip().casefold() for email in os.getenv('BIZIT_DISPUTE_REVIEWERS', '').split(',') if email.strip()
)
APP_ENV = os.getenv('APP_ENV','development').lower()

POLZA_TTS_MODEL = os.getenv('POLZA_TTS_MODEL', 'elevenlabs/eleven-v4').strip()
POLZA_TTS_VOICE = os.getenv('POLZA_TTS_VOICE', 's3TPKV1kjDlVtZbl4Ksh').strip()

POLZA_STT_MODEL = os.getenv('POLZA_STT_MODEL', 'openai/whisper-1').strip()
POLZA_STT_FALLBACK_MODEL = os.getenv('POLZA_STT_FALLBACK_MODEL', 'openai/whisper-large-v3-turbo').strip()
POLZA_STT_SECOND_FALLBACK_MODEL = os.getenv('POLZA_STT_SECOND_FALLBACK_MODEL', 'mistralai/voxtral-mini-transcribe').strip()

TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
TELEGRAM_RUN_LOCAL = os.getenv('BIZIT_TELEGRAM_RUN_LOCAL', '').lower() == 'true'
TELEGRAM_RUN_CRON = os.getenv('BIZIT_TELEGRAM_RUN_CRON', '').lower() == 'true'
TELEGRAM_WEB_URL = os.getenv('TELEGRAM_WEB_URL', '').rstrip('/')
TELEGRAM_LOOPBACK_URL = os.getenv('BIZIT_TELEGRAM_LOOPBACK_URL', '')

OAUTH_PUBLIC_ORIGIN = os.getenv('OAUTH_PUBLIC_ORIGIN', 'http://127.0.0.1:8001').strip().rstrip('/')
_local_http_origin = os.getenv('BIZIT_LOCAL_HTTP_ORIGIN', '')
if _local_http_origin and re.fullmatch(r'https?://(?:localhost|127[.]0[.]0[.]1|\[::1\])(?::[0-9]+)?', OAUTH_PUBLIC_ORIGIN):
    OAUTH_PUBLIC_ORIGIN = _local_http_origin
YANDEX_CLIENT_ID = os.getenv('YANDEX_CLIENT_ID', '').strip()
YANDEX_CLIENT_SECRET = os.getenv('YANDEX_CLIENT_SECRET', '').strip()
VK_CLIENT_ID = os.getenv('VK_CLIENT_ID', '').strip()

LEGAL_DOCUMENTS_FILE = os.getenv('LEGAL_DOCUMENTS_FILE', '').strip()
YANDEX_LEGAL_APPROVED = os.getenv('YANDEX_LEGAL_APPROVED', 'false').lower() == 'true'
