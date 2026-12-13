"""Opt-in local diagnostic JSONL; synthetic data only, never HTTP headers."""
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from app import config

logger = logging.getLogger(__name__)
TRACE_FOLDER = Path(__file__).resolve().parents[2] / '.local' / 'ai-traces'


def record(event, **payload):
    if not (config.AI_TRACE_ENABLED and config.APP_ENV == 'development' and config.AI_SYNTHETIC_ONLY_ACK):
        return
    try:
        folder = TRACE_FOLDER
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = folder / ('demo-dialogues.jsonl' if config.BIZIT_LOCAL_DEMO else 'dialogues.jsonl')
        data = json.dumps({'ts': datetime.now(timezone.utc).isoformat(), 'event': event, **payload},
                          ensure_ascii=False, default=str)
        # Do not record credentials even if the upstream unexpectedly echoes one.
        for name in ('POLZA_API_KEY', 'TELEGRAM_BOT_TOKEN', 'YANDEX_CLIENT_SECRET', 'SMTP_PASSWORD'):
            secret = getattr(config, name, '')
            if secret:
                data = data.replace(json.dumps(secret, ensure_ascii=False)[1:-1], '[REDACTED]')
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(path, flags, 0o600)
        with os.fdopen(fd, 'a', encoding='utf-8') as stream:
            if hasattr(os, 'fchmod'):
                os.fchmod(stream.fileno(), 0o600)
            stream.write(data + '\n')
    except OSError:
        logger.warning('Local AI trace could not be written')
