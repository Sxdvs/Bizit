import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / "chatbot" / ".env")
STORAGE = Path(os.getenv("BIZIT_STORAGE") or ROOT / "storage").resolve()
DATABASE_URL = "sqlite:///" + (STORAGE / "custdev.sqlite3").as_posix()
POLZA_BASE_URL = os.getenv("POLZA_BASE_URL", "https://polza.ai/api/v1").rstrip("/")
POLZA_MODEL = os.getenv("POLZA_MODEL", "deepseek/deepseek-v4.1-flash")
POLZA_API_KEY = os.getenv("POLZA_API_KEY", "")
AI_SYNTHETIC_ONLY_ACK = os.getenv("AI_SYNTHETIC_ONLY_ACK", "false").lower() == "true"
POLZA_PROVIDER_ORDER = [x.strip() for x in os.getenv("POLZA_PROVIDER_ORDER", "").split(",") if x.strip()]
BIZIT_LOCAL_DEMO = os.getenv("BIZIT_LOCAL_DEMO", "false").lower() == "true"
POLZA_TTS_MODEL = os.getenv("POLZA_TTS_MODEL", "elevenlabs/eleven-v4").strip()
POLZA_TTS_VOICE = os.getenv("POLZA_TTS_VOICE", "s3TPKV1kjDlVtZbl4Ksh").strip()

POLZA_STT_MODEL = os.getenv("POLZA_STT_MODEL", "openai/whisper-1").strip()
POLZA_STT_FALLBACK_MODEL = os.getenv("POLZA_STT_FALLBACK_MODEL", "openai/whisper-large-v3-turbo").strip()
