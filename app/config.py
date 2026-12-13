import os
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
POLZA_DIAGNOSTIC_MODEL = os.getenv('POLZA_DIAGNOSTIC_MODEL', '').strip()
POLZA_SCORING_MODEL = os.getenv('POLZA_SCORING_MODEL', '').strip()
POLZA_OCR_MODEL = os.getenv('POLZA_OCR_MODEL', 'openai/gpt-4o')
POLZA_TRANSCRIPTION_MODEL = os.getenv('POLZA_TRANSCRIPTION_MODEL', 'openai/whisper-large-v3-turbo')
POLZA_API_KEY = os.getenv('POLZA_API_KEY', '')
AI_TRACE_ENABLED = os.getenv('BIZIT_AI_TRACE', '').lower() == 'true'
AI_SYNTHETIC_ONLY_ACK = os.getenv('AI_SYNTHETIC_ONLY_ACK', 'false').lower() == 'true'
POLZA_PROVIDER_ORDER = [x.strip() for x in os.getenv('POLZA_PROVIDER_ORDER', '').split(',') if x.strip()]
EVIDENCE_REVIEWER_EMAILS = frozenset(
    email.strip().casefold() for email in os.getenv('EVIDENCE_REVIEWER_EMAILS', '').split(',') if email.strip()
)
BIZIT_LOCAL_DEMO = os.getenv('BIZIT_LOCAL_DEMO', 'false').lower() == 'true'
BIZIT_DEMO_AI = os.getenv('BIZIT_DEMO_AI', 'false').lower() == 'true'
BIZIT_DEMO_LOGIN_TOKEN = os.getenv('BIZIT_DEMO_LOGIN_TOKEN', '')
APP_ENV = os.getenv('APP_ENV','development').lower()
PROJECT_WEBSOCKET = os.getenv('BIZIT_PROJECT_WEBSOCKET', '').lower() == 'true'
FRONTEND_BUNDLE = os.getenv('BIZIT_FRONTEND_BUNDLE', '').lower() == 'true'

POLZA_TTS_MODEL = os.getenv('POLZA_TTS_MODEL', 'elevenlabs/eleven-v4').strip()
POLZA_TTS_VOICE = os.getenv('POLZA_TTS_VOICE', 's3TPKV1kjDlVtZbl4Ksh').strip()

POLZA_STT_MODEL = os.getenv('POLZA_STT_MODEL', 'openai/whisper-large-v3-turbo').strip()
POLZA_STT_FALLBACK_MODEL = os.getenv('POLZA_STT_FALLBACK_MODEL', 'ai-sage/gigaam-v3').strip()
POLZA_STT_SECOND_FALLBACK_MODEL = os.getenv('POLZA_STT_SECOND_FALLBACK_MODEL', 'mistralai/voxtral-mini-transcribe').strip()

TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
TELEGRAM_RUN_LOCAL = os.getenv('BIZIT_TELEGRAM_RUN_LOCAL', '').lower() == 'true'
TELEGRAM_RUN_CRON = os.getenv('BIZIT_TELEGRAM_RUN_CRON', '').lower() == 'true'
TELEGRAM_WEB_URL = os.getenv('TELEGRAM_WEB_URL', '').rstrip('/')
TELEGRAM_LOOPBACK_URL = os.getenv('BIZIT_TELEGRAM_LOOPBACK_URL', '')

OAUTH_PUBLIC_ORIGIN = os.getenv('OAUTH_PUBLIC_ORIGIN', 'http://127.0.0.1:8000').strip().rstrip('/')
YANDEX_CLIENT_ID = os.getenv('YANDEX_CLIENT_ID', '').strip()
YANDEX_CLIENT_SECRET = os.getenv('YANDEX_CLIENT_SECRET', '').strip()
VK_CLIENT_ID = os.getenv('VK_CLIENT_ID', '').strip()

SMTP_HOST = os.getenv('SMTP_HOST', '').strip()
SMTP_MODE = os.getenv('SMTP_MODE', 'ssl').strip().lower()
SMTP_PORT = int(os.getenv('SMTP_PORT') or (465 if SMTP_MODE == 'ssl' else 587))
SMTP_FROM = os.getenv('SMTP_FROM', '').strip()
SMTP_USERNAME = os.getenv('SMTP_USERNAME', '').strip()
SMTP_PASSWORD = os.getenv('SMTP_PASSWORD', '')

SETTLEMENT_OPERATOR_EMAILS = frozenset(
    value.strip().casefold() for value in os.getenv('SETTLEMENT_OPERATOR_EMAILS', '').split(',') if value.strip()
)
SETTLEMENT_CHECKOUT_HOSTS = frozenset(
    value.strip().lower() for value in os.getenv('SETTLEMENT_CHECKOUT_HOSTS', '').split(',') if value.strip()
)

# Optional company registry integration; remains server-side.
DADATA_API_KEY = os.getenv('DADATA_API_KEY', '').strip()
