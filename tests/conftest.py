"""Test setup: every test session uses a throwaway SQLite database and no real API keys."""

import os
import tempfile
from pathlib import Path

# Must be set before any aicmo module is imported (the DB path is read at import time).
_TMP = Path(tempfile.mkdtemp(prefix="aicmo-tests-"))
os.environ["AICMO_DB_PATH"] = str(_TMP / "test.db")
os.environ["AICMO_ENABLE_SCHEDULER"] = "0"
os.environ["AICMO_AUTO_PUBLISH"] = "0"
for _key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "TWITTER_BEARER_TOKEN", "TWITTER_API_KEY", "REDDIT_CLIENT_ID",
             "LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET"):
    os.environ.pop(_key, None)
