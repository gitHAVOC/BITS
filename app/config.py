"""Runtime configuration, read from environment variables at call time.

Reading at call time (not import time) lets tests point each test at its own database
with ``monkeypatch.setenv`` and lets one process serve several configurations.
"""

from __future__ import annotations

import os

DEFAULT_DB_PATH = "data/framework.db"


def db_path() -> str:
    return os.environ.get("DB_PATH", DEFAULT_DB_PATH)
