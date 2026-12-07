"""One shared client for every SEC request.

Design choices (why):
- A single client means the SEC rules (User-Agent, rate limit, caching) are enforced in one
  place, so no other module can accidentally break them.
- Responses are cached on disk keyed by URL, so re-running the pipeline never re-downloads a
  filing. Filings never change after acceptance, so caching them forever is safe. The only
  thing that changes is a company's submissions list, which callers can refresh explicitly.
- Retries back off exponentially on 429 (too many requests) and 5xx (server errors), and honor
  the server's Retry-After header, which is the polite way to handle a busy server.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Callable

import requests
from dotenv import load_dotenv

import config

RETRY_STATUSES = {429, 500, 502, 503, 504}


class SecConfigError(RuntimeError):
    """Raised when the SEC User-Agent is missing or not descriptive."""


def load_user_agent() -> str:
    """Read SEC_USER_AGENT from .env. The SEC asks for a real name and email."""
    load_dotenv(config.ROOT / ".env")
    ua = (os.getenv("SEC_USER_AGENT") or "").strip().strip('"')
    if not ua or "@" not in ua or ua == "Your Name your@email.com":
        raise SecConfigError(
            "SEC_USER_AGENT is not set. Copy .env.example to .env and set it to "
            '"Your Name your@email.com" (the SEC requires a contact email).'
        )
    return ua


class SecClient:
    def __init__(
        self,
        user_agent: str | None = None,
        cache_dir: Path = config.SEC_CACHE_DIR,
        max_rps: float = config.SEC_MAX_REQUESTS_PER_SECOND,
        max_retries: int = config.SEC_MAX_RETRIES,
        backoff_base: float = config.SEC_BACKOFF_BASE_SECONDS,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.user_agent = user_agent or load_user_agent()
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval = 1.0 / max_rps
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.session = session or requests.Session()
        self.session.headers.update(
            {"User-Agent": self.user_agent, "Accept-Encoding": "gzip, deflate"}
        )
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        self.network_requests = 0  # counted so runs can report how many real downloads happened
        self.cache_hits = 0

    # -- caching ---------------------------------------------------------------------------
    def cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode()).hexdigest()[:32]
        suffix = Path(url.split("?")[0]).suffix or ".bin"
        return self.cache_dir / f"{digest}{suffix}"

    # -- throttling ------------------------------------------------------------------------
    def _throttle(self) -> None:
        now = self._clock()
        if self._last_request is not None:
            wait = self.min_interval - (now - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()

    # -- public API ------------------------------------------------------------------------
    def get(self, url: str, refresh: bool = False) -> bytes:
        """Return the body for `url`, from cache when possible."""
        path = self.cache_path(url)
        if path.exists() and not refresh:
            self.cache_hits += 1
            return path.read_bytes()

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            self.network_requests += 1
            try:
                resp = self.session.get(url, timeout=30)
            except requests.RequestException as exc:  # network hiccup: retry with backoff
                last_error = exc
                self._sleep(self.backoff_base * (2**attempt))
                continue
            if resp.status_code == 200:
                tmp = path.with_suffix(path.suffix + ".part")
                tmp.write_bytes(resp.content)
                tmp.replace(path)  # atomic: a crash never leaves a half-written cache file
                return resp.content
            if resp.status_code in RETRY_STATUSES:
                retry_after = resp.headers.get("Retry-After")
                delay = (
                    float(retry_after)
                    if retry_after and retry_after.isdigit()
                    else self.backoff_base * (2**attempt)
                )
                last_error = requests.HTTPError(f"{resp.status_code} for {url}")
                self._sleep(delay)
                continue
            resp.raise_for_status()  # 403/404 etc.: not worth retrying
        raise RuntimeError(f"SEC request failed after retries: {url}") from last_error

    def get_json(self, url: str, refresh: bool = False) -> dict:
        return json.loads(self.get(url, refresh=refresh))

    def get_text(self, url: str, refresh: bool = False) -> str:
        return self.get(url, refresh=refresh).decode("utf-8", errors="replace")
