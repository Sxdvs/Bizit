"""Explicit model selection by operation. Existing configured models remain the defaults."""
from app import config


def chat_model(kind):
    if kind == 'diagnostic':
        return config.POLZA_DIAGNOSTIC_MODEL or config.POLZA_MODEL
    if kind == 'scoring':
        return config.POLZA_SCORING_MODEL or config.POLZA_MODEL
    raise ValueError('This chat does not call an AI model')


def voice_models():
    primary = config.POLZA_STT_MODEL
    if not primary:
        return ()
    first = config.POLZA_STT_FALLBACK_MODEL
    second = config.POLZA_STT_SECOND_FALLBACK_MODEL if first else None
    return tuple(dict.fromkeys(filter(None, (primary, first, second))))
