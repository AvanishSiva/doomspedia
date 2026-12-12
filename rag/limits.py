import hashlib
import hmac
import logging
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

# The counter key holds a keyed hash of the IP, never the IP itself: under GDPR an IP address is
# personal data. Set IP_SALT as a secret in production; the dev default only keeps dev working.
IP_SALT = os.environ.get("IP_SALT", "dev-only-salt").encode()

log = logging.getLogger("limits")
if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") and "IP_SALT" not in os.environ:
    log.warning("IP_SALT is not set on Lambda: IP hashes use the public dev salt")


class Store(Protocol):
    def increment(self, key: str, expires_at: float) -> int:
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

def ip_hash(ip: str) -> str:
    return hmac.new(IP_SALT, ip.encode(), hashlib.sha256).hexdigest()[:16]

def next_utc_midnight(now: datetime) -> datetime:
    return datetime(now.year, now.month, now.day, tzinfo=timezone.utc) + timedelta(days=1)

def check_limit(store: Store, ip: str, token: str | None = None, now: datetime | None = None) -> LimitResult:
    if is_recruiter(token):
        return LimitResult(allowed=True, remaining=None, reset_at=None)

    now  = now or datetime.now(timezone.utc)
    reset_at = next_utc_midnight(now)
    count = store.increment(f"ip:{ip_hash(ip)}:{now.date().isoformat()}", reset_at.timestamp())
    return LimitResult(allowed=count <= DAILY_LIMIT, remaining=max(DAILY_LIMIT - count, 0), reset_at=reset_at)


class DynamoStore:

    def __init__(self, table_name: str, endpoint_url: str | None = None):
        import boto3
        from botocore.config import Config

        # Short timeouts and few retries: a slow DynamoDB must not hold up /ask (api.py fails open).
        config = Config(connect_timeout=2, read_timeout=2, retries={"max_attempts": 2, "mode": "standard"})
        self._table = boto3.resource("dynamodb", endpoint_url=endpoint_url, config=config).Table(table_name)

    def increment(self, key: str, expires_at: float) -> int:
        response = self._table.update_item(
            Key={"pk": key},
            UpdateExpression="ADD #count :one SET #ttl = :ttl",
            ExpressionAttributeNames={"#count": "count", "#ttl": "expires_at"},
            ExpressionAttributeValues={":one": 1, ":ttl": int(expires_at)},
            ReturnValues="UPDATED_NEW",
        )
        return int(response["Attributes"]["count"])

def make_store() -> Store:
    kind = os.environ.get("STORE", "memory")
    if kind == "memory":
        return InMemoryStore()
    if kind == "dynamo":
        return DynamoStore(os.environ.get("LIMITS_TABLE", "doomspedia-limits"), os.environ.get("DYNAMO_ENDPOINT"))
    raise ValueError(f"STORE must be 'memory' or 'dynamo', got {kind!r}")
