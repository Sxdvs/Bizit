from hashlib import sha256
from os.path import normcase
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_WORKSPACE_ID = sha256(normcase(str(ROOT)).encode()).hexdigest()
