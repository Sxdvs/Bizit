"""Always use a disposable database and keep external requests disabled."""

import os
import tempfile

folder = tempfile.TemporaryDirectory()
os.environ.update(
    BIZIT_STORAGE=folder.name,
    BIZIT_LOCAL_DEMO="false",
    POLZA_API_KEY="",
    AI_SYNTHETIC_ONLY_ACK="false",
    POLZA_PROVIDER_ORDER="",
)


def pytest_sessionfinish():
    from app.db import engine

    engine.dispose()
    folder.cleanup()
