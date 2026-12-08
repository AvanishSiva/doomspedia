import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import limits  # noqa: E402
from limits import InMemoryStore, check_limit  # noqa: E402

NOON = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)


def test_ten_allowed_then_limited():
    store = InMemoryStore()
    results = [check_limit(store, "1.2.3.4", now=NOON) for _ in range(11)]
    assert all(r.allowed for r in results[:10])
    assert results[9].remaining == 0
    assert not results[10].allowed
    assert results[10].reset_at == NOON.replace(hour=0) + timedelta(days=1)


def test_each_ip_has_its_own_count():
    store = InMemoryStore()
    for _ in range(10):
        check_limit(store, "1.1.1.1", now=NOON)
    assert check_limit(store, "2.2.2.2", now=NOON).allowed


def test_new_day_resets_the_count():
    store = InMemoryStore()
    for _ in range(11):
        check_limit(store, "1.1.1.1", now=NOON)
    tomorrow = NOON + timedelta(hours=12, minutes=1)
    assert check_limit(store, "1.1.1.1", now=tomorrow).allowed


def test_recruiter_token_skips_the_limit(monkeypatch):
    monkeypatch.setattr(limits, "RECRUITER_TOKENS", ["secret-abc"])
    store = InMemoryStore()
    for _ in range(11):
        check_limit(store, "1.1.1.1", now=NOON)
    r = check_limit(store, "1.1.1.1", token="secret-abc", now=NOON)
    assert r.allowed and r.remaining is None


def test_wrong_token_still_limited(monkeypatch):
    monkeypatch.setattr(limits, "RECRUITER_TOKENS", ["secret-abc"])
    store = InMemoryStore()
    for _ in range(10):
        check_limit(store, "1.1.1.1", now=NOON)
    assert not check_limit(store, "1.1.1.1", token="guess", now=NOON).allowed