"""Persistent TTL cache (SQLite). Used for tool results, LLM answers and guardrail verdicts."""
import hashlib
import json
import re
import time

import config
import store


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def make_key(ns: str, *parts) -> str:
    raw = json.dumps([ns, *parts], sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def get(ns: str, key: str):
    if not config.CACHE_ENABLED:
        return None
    rows = store.execute("SELECT value, expires FROM cache WHERE key=?", (key,))
    if not rows:
        return None
    value, expires = rows[0]
    if expires < time.time():
        store.execute("DELETE FROM cache WHERE key=?", (key,))
        return None
    store.execute("UPDATE cache SET hits=hits+1 WHERE key=?", (key,))
    return value


def put(ns: str, key: str, value: str, ttl: int):
    if config.CACHE_ENABLED and value:
        store.execute(
            "INSERT OR REPLACE INTO cache(key, ns, value, expires, hits) VALUES (?,?,?,?,0)",
            (key, ns, value, time.time() + ttl),
        )


def cached_call(ns: str, ttl: int, fn, *args):
    """Return (value, cache_hit). Failures and empty results are never cached."""
    key = make_key(ns, *[normalize(a) for a in args])
    hit = get(ns, key)
    if hit is not None:
        return hit, True
    value = fn(*args)
    put(ns, key, value, ttl)
    return value, False


def stats():
    rows = store.execute("SELECT ns, COUNT(*), COALESCE(SUM(hits),0) FROM cache GROUP BY ns")
    return {ns: {"entries": n, "hits": h} for ns, n, h in rows}


def purge_expired():
    store.execute("DELETE FROM cache WHERE expires < ?", (time.time(),))
