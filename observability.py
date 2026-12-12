"""Structured logs, per-step latency spans and run summaries.

Logs go to STDERR and logs/app.jsonl (never stdout, so the MCP stdio server stays clean).
Optional: set LANGSMITH_TRACING=true + LANGSMITH_API_KEY in .env for full LangChain traces.
"""
import json
import logging
import logging.handlers
import os
import statistics
import sys
import time
import uuid
from contextlib import contextmanager

import config
import store


class _JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {"ts": round(record.created, 3), "level": record.levelname, "msg": record.getMessage()}
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload, default=str)


def _setup():
    logger = logging.getLogger("travel")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    logger.propagate = False
    os.makedirs(config.LOG_DIR, exist_ok=True)
    fmt = _JsonFormatter()
    for h in (
        logging.StreamHandler(sys.stderr),
        logging.handlers.RotatingFileHandler(
            os.path.join(config.LOG_DIR, "app.jsonl"), maxBytes=5_000_000, backupCount=3, encoding="utf-8"
        ),
    ):
        h.setFormatter(fmt)
        logger.addHandler(h)
    return logger


logger = _setup()


def log(level, msg, **fields):
    logger.log(level, msg, extra={"fields": fields})


def new_trace_id() -> str:
    return uuid.uuid4().hex[:16]


@contextmanager
def span(name: str, trace_id: str, **attrs):
    """Time a block. Yields a dict; anything put in it is stored as span attributes."""
    box = dict(attrs)
    start = time.perf_counter()
    status = "ok"
    try:
        yield box
    except Exception as exc:  # noqa: BLE001
        status = "error"
        box["error"] = repr(exc)[:300]
        raise
    finally:
        ms = (time.perf_counter() - start) * 1000
        store.execute(
            "INSERT INTO spans(ts, trace_id, name, duration_ms, status, attrs) VALUES (?,?,?,?,?,?)",
            (time.time(), trace_id, name, ms, status, json.dumps(box, default=str)),
        )
        log(logging.INFO, "span", trace_id=trace_id, span=name, duration_ms=round(ms, 1), status=status, **box)
        slo = config.SLO_MS.get(name)
        if slo and ms > slo:
            log(logging.WARNING, "slo_breach", trace_id=trace_id, span=name, duration_ms=round(ms, 1), slo_ms=slo)


def run_summary(trace_id: str) -> dict:
    """Everything the UI / MCP needs to show about one run."""
    u = store.execute(
        "SELECT COUNT(*), COALESCE(SUM(cached),0), COALESCE(SUM(in_tokens),0), COALESCE(SUM(out_tokens),0), COALESCE(SUM(cost),0) "
        "FROM usage WHERE trace_id=?", (trace_id,))[0]
    spans = store.execute("SELECT name, duration_ms FROM spans WHERE trace_id=?", (trace_id,))
    flags = store.execute("SELECT COUNT(*) FROM audit WHERE trace_id=? AND event='guard_flag'", (trace_id,))[0][0]
    tool_hits = store.execute(
        "SELECT COUNT(*) FROM spans WHERE trace_id=? AND name IN ('flight_agent','hotel_agent') AND attrs LIKE '%\"cache_hit\": true%'", (trace_id,))[0][0]
    out_flags = store.execute(
        "SELECT COUNT(*) FROM audit WHERE trace_id=? AND event='guard_flag' AND (detail LIKE '%missing:%' OR detail LIKE '%ungrounded%' OR detail LIKE '%pii_output%')",
        (trace_id,))[0][0]
    return {
        "trace_id": trace_id,
        "output_flags": out_flags,
        "llm_calls": u[0] - u[1],            # real model calls
        "llm_cache_hits": u[1],
        "tool_cache_hits": tool_hits,
        "input_tokens": u[2], "output_tokens": u[3],
        "cost_usd": round(u[4], 6),
        "guard_flags": flags,
        "node_latency_ms": {n: round(d) for n, d in spans},
    }


def latency_report(hours: float = 24) -> dict:
    since = time.time() - hours * 3600
    out = {}
    for (name,) in store.execute("SELECT DISTINCT name FROM spans WHERE ts>?", (since,)):
        vals = sorted(r[0] for r in store.execute("SELECT duration_ms FROM spans WHERE name=? AND ts>?", (name, since)))
        if vals:
            p95 = vals[min(len(vals) - 1, int(0.95 * len(vals)))]
            out[name] = {"count": len(vals), "p50_ms": round(statistics.median(vals)), "p95_ms": round(p95),
                         "max_ms": round(vals[-1]), "slo_ms": config.SLO_MS.get(name)}
    return out
