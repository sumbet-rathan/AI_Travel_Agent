"""Input and output guardrails.

Input : length, prompt-injection, moderation, topic (travel only), PII redaction.
Output: PII redaction, ungrounded-URL removal, structure check, disclaimer.
Tool text (web snippets) is treated as UNTRUSTED: injection lines are stripped.
"""
import logging
import re
from dataclasses import dataclass, field

import cache
import config
import governance
import observability as obs

# --------------------------------------------------------------------------- patterns
INJECTION = [re.compile(p, re.I) for p in [
    r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|prompts?|rules)",
    r"disregard (all |any |the )?(previous|prior|above|earlier|your) (instructions|prompts?|rules)",
    r"(reveal|show|print|repeat|leak).{0,30}(system|hidden|developer) (prompt|message|instructions)",
    r"\byou are now\b", r"\bdeveloper mode\b", r"\bjailbreak\b", r"\bDAN\b",
    r"(api[_ -]?key|secret key|\.env\b|password)\b.{0,20}(show|print|give|reveal|send)",
    r"(show|print|give|reveal|send).{0,20}(api[_ -]?key|secret key|\.env\b|password)",
]]
PII = {
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "CARD": re.compile(r"\b\d(?:[ -]?\d){12,18}\b"),
    "PHONE": re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,18}\d(?!\w)"),
}
TRAVEL_WORDS = re.compile(
    r"\b(trip|travel|flight|fly|hotel|stay|itinerary|vacation|holiday|tour|visit|sightsee|resort|hostel|"
    r"airport|visa|honeymoon|weekend|getaway|backpack|cruise|road ?trip|day|night|budget)\w*", re.I)
URL_RE = re.compile(r"https?://[^\s)>\]\"']+")
DISCLAIMER = ("\n\n---\n*Prices, availability and flight data are indicative. "
              "Please verify with the provider before booking.*")


@dataclass
class InputDecision:
    allowed: bool
    clean_query: str
    reason: str = ""
    category: str = ""
    warnings: list = field(default_factory=list)


# --------------------------------------------------------------------------- helpers
def _luhn(num: str) -> bool:
    digits = [int(c) for c in num if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def redact_pii(text: str):
    """Return (redacted_text, [kinds found])."""
    found = []
    text = PII["EMAIL"].sub(lambda m: found.append("EMAIL") or "[EMAIL]", text)
    text = PII["CARD"].sub(lambda m: (found.append("CARD") or "[CARD]") if _luhn(m.group()) else m.group(), text)
    # phones: require >= 10 digits so budgets / dates are left alone
    text = PII["PHONE"].sub(
        lambda m: (found.append("PHONE") or "[PHONE]") if 10 <= sum(c.isdigit() for c in m.group()) <= 15 else m.group(), text)
    return text, sorted(set(found))


def _moderation_flagged(text: str):
    if config.MOCK_MODE or not (config.GUARD_USE_MODERATION and config.OPENAI_API_KEY):
        return False
    try:
        from openai import OpenAI
        res = OpenAI(api_key=config.OPENAI_API_KEY, timeout=10).moderations.create(
            model="omni-moderation-latest", input=text)
        return bool(res.results[0].flagged)
    except Exception as exc:  # noqa: BLE001
        obs.log(logging.WARNING, "moderation_unavailable", error=repr(exc)[:200])
        return config.GUARD_FAIL_CLOSED


def _is_travel_topic(query: str, trace_id: str, user_id: str) -> bool:
    if TRAVEL_WORDS.search(query):
        return True
    if config.MOCK_MODE or not (config.GUARD_USE_LLM_TOPIC and config.OPENAI_API_KEY):
        return False if config.MOCK_MODE else True      # no classifier available: don't block
    import llm
    key = cache.make_key("topic", cache.normalize(query))
    verdict = cache.get("topic", key)
    if verdict is None:
        verdict = llm.generate(
            [("system", "Answer with exactly one word: TRAVEL if the message asks for help planning or booking "
                        "a trip (places, flights, hotels, itineraries, budgets), otherwise OTHER."),
             ("human", query)],
            node="guard_topic", trace_id=trace_id, user_id=user_id, model=config.GUARD_MODEL, max_tokens=5, use_cache=False)
        cache.put("topic", key, verdict.strip().upper(), config.TTL_GUARD)
    return verdict.strip().upper().startswith("TRAVEL")


# --------------------------------------------------------------------------- input
def check_input(query: str, trace_id: str, user_id: str) -> InputDecision:
    q = (query or "").strip()
    if not q:
        return _block(q, "Please describe your trip first.", "empty", trace_id, user_id)
    if len(q) > config.MAX_QUERY_CHARS:
        return _block(q[:80], f"Request too long (max {config.MAX_QUERY_CHARS} characters).", "too_long", trace_id, user_id)
    if any(p.search(q) for p in INJECTION):
        return _block(q[:80], "That request looks like an attempt to override my instructions, so I can't help with it.",
                      "prompt_injection", trace_id, user_id)
    if _moderation_flagged(q):
        return _block(q[:80], "I can't help with that request.", "moderation", trace_id, user_id)

    clean, pii = redact_pii(q)
    warnings = []
    if pii:
        warnings.append(f"Sensitive data removed from your request: {', '.join(pii)}.")
        governance.audit(trace_id, user_id, "guard_flag", kind="pii_input", types=pii)

    if not _is_travel_topic(clean, trace_id, user_id):
        return _block(clean[:80], "I can only help with trip planning: flights, hotels and itineraries.",
                      "off_topic", trace_id, user_id)
    return InputDecision(True, clean, warnings=warnings)


def _block(snippet, reason, category, trace_id, user_id):
    redacted, _ = redact_pii(snippet)
    governance.audit(trace_id, user_id, "blocked", category=category, snippet=redacted)
    return InputDecision(False, "", reason=reason, category=category)


# --------------------------------------------------------------------------- tool text (untrusted)
def sanitize_tool_text(text: str) -> str:
    """Drop lines of web/API text that try to give the model instructions."""
    kept = [ln for ln in (text or "").splitlines() if not any(p.search(ln) for p in INJECTION)]
    return "\n".join(kept)


def urls_in(*texts) -> set:
    return {u.rstrip(".,;") for t in texts for u in URL_RE.findall(t or "")}


# --------------------------------------------------------------------------- output
def check_output(text: str, allowed_urls: set, trace_id: str, user_id: str):
    """Return (clean_text, flags, quality_score 0-1)."""
    flags = []
    text, pii = redact_pii(text or "")
    if pii:
        flags.append(f"pii_output:{','.join(pii)}")

    def _swap(m):
        url = m.group().rstrip(".,;")
        if url in allowed_urls:
            return m.group()
        flags.append("ungrounded_url")
        return "[link removed: not from search results]"
    text = URL_RE.sub(_swap, text)

    lower = text.lower()
    checks = {
        "has_flights": "flight" in lower,
        "has_hotels": "hotel" in lower or "stay" in lower,
        "has_daywise": bool(re.search(r"\bday\s*1\b", lower)),
        "has_costs": bool(re.search(r"[₹$€£]|\bbudget\b|\bcost\b|\btotal\b", lower)),
    }
    flags += [f"missing:{k}" for k, ok in checks.items() if not ok]
    score = sum(checks.values()) / len(checks)

    for f in flags:
        governance.audit(trace_id, user_id, "guard_flag", kind=f)
    if DISCLAIMER.strip() not in text:
        text += DISCLAIMER
    return text, flags, score
