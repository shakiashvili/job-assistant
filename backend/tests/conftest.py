import os
import sys
import tempfile
from pathlib import Path
import pytest

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

# Isolate all pytest runs from the user's live data/job_assistant.db
_test_storage = tempfile.TemporaryDirectory(prefix="talentflow_pytest_")
os.environ["TALENTFLOW_TEST_DATA_DIR"] = _test_storage.name
_tmp_db_file = Path(_test_storage.name) / "suite.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db_file.as_posix()}"
# Keep OTP delivery and AI tests deterministic regardless of local developer backend/.env preferences
os.environ["OTP_EMAIL_ENABLED"] = "true"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""


@pytest.fixture(scope="session", autouse=True)
def _init_isolated_test_db():
    from app.db.database import init_db, engine

    init_db()
    yield
    try:
        engine.dispose()
    except Exception:
        pass
    _test_storage.cleanup()
