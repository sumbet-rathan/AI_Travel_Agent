"""Governance: identity hygiene, model allow-list, rate limits, spend caps, usage + audit trail."""
import json
import logging
import re
import time

import config
import observability as obs
import store


def sanitize_user_id(raw) -> str:
    """User IDs end up in DB keys and logs: keep them boring."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", str(raw or "").strip())[:64]
    return cleaned or "anonymous"


def check_model_allowed(model: str):
    if model not in config.ALLOWED_MODELS:
        raise PermissionError(f"Model '{model}' is not on the allow-list ({sorted(config.ALLOWED_MODELS)}).")


def cost_usd(model: str, in_tokens: int, out_tokens: int) -> float:
    price = config.PRICING.get(model)
    if not price:
        obs.log(logging.WARNING, "pricing_unknown", model=model)
        return 0.0
    return (in_tokens * price[0] + out_tokens * price[1]) / 1_000_000


def _spend(user_id=None, hours=24) -> float:
    since = time.time() - hours * 3600
    if user_id:
        row = store.execute("SELECT COALESCE(SUM(cost),0) FROM usage WHERE user_id=? AND ts>?", (user_id, since))
    else:
        row = store.execute("SELECT COALESCE(SUM(cost),0) FROM usage WHERE ts>?", (since,))
    return row[0][0]


def check_request(user_id: str):
    """Return (allowed, reason). Call before doing any paid work."""
    since = time.time() - 3600
    n = store.execute("SELECT COUNT(*) FROM requests WHERE user_id=? AND ts>?", (user_id, since))[0][0]
    if n >= config.MAX_REQ_PER_HOUR:
        return False, f"Rate limit reached ({config.MAX_REQ_PER_HOUR} plans per hour). Please try again later."
    if _spend(user_id) >= config.USER_DAILY_BUDGET_USD:
        return False, "Your daily usage budget has been used up. It resets within 24 hours."
    if _spend() >= config.GLOBAL_DAILY_BUDGET_USD:
        return False, "The service has reached its daily budget. Please try again tomorrow."
    return True, ""


def register_request(user_id: str):
    store.execute("INSERT INTO requests(ts, user_id) VALUES (?,?)", (time.time(), user_id))


def record_usage(trace_id, user_id, node, model, in_tokens, out_tokens, cached=False):
    cost = 0.0 if cached else cost_usd(model, in_tokens, out_tokens)
    store.execute(
        "INSERT INTO usage(ts, trace_id, user_id, node, model, in_tokens, out_tokens, cost, cached) VALUES (?,?,?,?,?,?,?,?,?)",
        (time.time(), trace_id, user_id, node, model, in_tokens, out_tokens, cost, int(cached)),
    )
    return cost


def audit(trace_id, user_id, event, **detail):
    """Append-only audit record. Never put raw queries or PII in `detail` (use hashes / redacted text)."""
    store.execute(
        "INSERT INTO audit(ts, trace_id, user_id, event, detail) VALUES (?,?,?,?,?)",
        (time.time(), trace_id, user_id, event, json.dumps(detail, default=str)),
    )
    obs.log(logging.INFO, "audit", trace_id=trace_id, user_id=user_id, event=event, **detail)


def enforce_retention():
    cutoff = time.time() - config.AUDIT_RETENTION_DAYS * 86400
    for table in ("audit", "spans", "usage", "requests"):
        store.execute(f"DELETE FROM {table} WHERE ts < ?", (cutoff,))


def usage_report(hours: float = 24) -> dict:
    since = time.time() - hours * 3600
    rows = store.execute(
        "SELECT user_id, COUNT(*), SUM(in_tokens), SUM(out_tokens), SUM(cost) FROM usage WHERE ts>? GROUP BY user_id ORDER BY 5 DESC",
        (since,))
    blocked = store.execute("SELECT COUNT(*) FROM audit WHERE ts>? AND event='blocked'", (since,))[0][0]
    return {
        "window_hours": hours,
        "total_cost_usd": round(_spend(hours=hours), 4),
        "blocked_requests": blocked,
        "per_user": [{"user_id": u, "llm_calls": c, "in_tokens": i, "out_tokens": o, "cost_usd": round(k or 0, 4)}
                     for u, c, i, o, k in rows],
    }
