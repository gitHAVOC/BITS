"""Small helpers shared by the command-line scripts."""

from __future__ import annotations

import os
import sys
import warnings
from pathlib import Path
from typing import Any, Optional

# macOS system Python links LibreSSL; urllib3 v2 warns on import. Harmless for local HTTP.
warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")

import requests  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FRAMEWORK_URL = "http://127.0.0.1:8000"


class ScriptError(Exception):
    """An expected failure: print one line and exit with ``code``, no traceback."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.code = code


def framework_url(override: Optional[str] = None) -> str:
    return (override or os.environ.get("FRAMEWORK_URL") or DEFAULT_FRAMEWORK_URL).rstrip("/")


def new_http(api_key: Optional[str] = None) -> Any:
    """requests.Session that sends ``X-API-Key`` (argument, else FRAMEWORK_API_KEY)."""
    session = requests.Session()
    api_key = api_key or os.environ.get("FRAMEWORK_API_KEY")
    if api_key:
        session.headers["X-API-Key"] = api_key
    return session


class ApiClient:
    """Thin JSON client for the framework API. ``http`` is a requests.Session or a TestClient."""

    def __init__(self, base_url: str, http: Any = None, timeout: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.http = http if http is not None else new_http()
        self.timeout = timeout

    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}{path}"
        try:
            if self.timeout is not None and "testserver" not in self.base_url:
                kwargs.setdefault("timeout", self.timeout)
            response = getattr(self.http, method)(url, **kwargs)
        except Exception as exc:  # connection refused, DNS, timeout
            raise ScriptError(f"cannot reach framework API at {self.base_url}: {exc}") from exc
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except Exception:
                detail = response.text
            raise ScriptError(f"{method.upper()} {path} -> HTTP {response.status_code}: {detail}")
        return response.json() if response.content else None

    def get(self, path: str, **kwargs: Any) -> Any:
        return self._call("get", path, **kwargs)

    def post(self, path: str, payload: Optional[dict] = None, **kwargs: Any) -> Any:
        return self._call("post", path, json=payload, **kwargs)


def ensure_repo_on_path() -> None:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
