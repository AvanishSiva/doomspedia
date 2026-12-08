import hmac
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DAILY_LIMIT = int(os.environ.get("DAILY_LIMIT", "10"))
RECRUITER_TOKENS = [token.strip() for token in os.environ.get("RECRUITER_TOKEN", "").split(",") if token.strip()]


class Store(Protocol):
    def increment(self, key: str, exprires_at: float) -> int:
        ...


class InMemoryStore:

    def __init__(self):
        self._counts : dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def increment(self, key: str, expires_at: float) -> int:
        with self._lock:
            now = time.time()
            self._counts = {k :v for k, v in self._counts.items() if v[1] > now}
            count = self._counts.get(key, (0, expires_at))[0] + 1
            self._counts[key] = (count, expires_at)
            return count

@dataclass
class LimitResult:
    allowed: bool
    remaining: int | None  
    reset_at: datetime | None

def is_recruiter(token: str | None) -> bool:
    return bool(token) and any(hmac.compare_digest(token.encode(), t.encode()) for t in RECRUITER_TOKENS)

def next_utc_midnight(now: datetime) -> datetime:
    return datetime(now.year, now.month, now.day, tzinfo=timezone.utc) + timedelta(days=1)

def check_limit(store: Store, ip: str, token: str | None = None, now: datetime | None = None) -> LimitResult:
    if is_recruiter(token):
        return LimitResult(allowed=True, remaining=None, reset_at=None)

    now  = now or datetime.now(timezone.utc)
    reset_at = next_utc_midnight(now)
    count = store.increment(f"ip:{ip}:{now.date().isoformat()}", reset_at.timestamp())
    return LimitResult(allowed=count <= DAILY_LIMIT, remaining=max(DAILY_LIMIT - count, 0), reset_at=reset_at)