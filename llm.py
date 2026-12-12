"""One door for every model call: allow-list, cache, retries/timeouts, latency span, token+cost accounting."""
import logging
import re

import cache
import config
import governance
import observability as obs

_clients = {}


class LLMUnavailable(RuntimeError):
    pass


def _supports_temperature(model: str) -> bool:
    # o-series and gpt-5 reasoning models reject a custom temperature
    return not re.match(r"^(o\d|gpt-5)", model)


def _client(model: str, max_tokens):
    key = (model, max_tokens)
    if key not in _clients:
        if not config.OPENAI_API_KEY:
            raise LLMUnavailable("OPENAI_API_KEY is not set. Add it to your .env file.")
        from langchain_openai import ChatOpenAI
        kwargs = dict(model=model, api_key=config.OPENAI_API_KEY, timeout=config.LLM_TIMEOUT_S,
                      max_retries=config.LLM_MAX_RETRIES)
        if _supports_temperature(model):
            kwargs["temperature"] = config.TEMPERATURE
        if max_tokens:
            kwargs["max_completion_tokens"] = max_tokens
        _clients[key] = ChatOpenAI(**kwargs)
    return _clients[key]


def _mock_reply(messages) -> str:
    text = " ".join(str(m[1]) for m in messages)
    m = re.search(r"(\d+)[- ]day", text, re.I)
    days = int(m.group(1)) if m else 3
    req = re.search(r"Request: (.*)", text)
    topic = req.group(1)[:120] if req else ""
    body = "\n".join(f"**Day {d}** - sightseeing and local food" for d in range(1, days + 1))
    return (f"## Flights\nSee flight options above.\n## Hotels\nSee hotel shortlist above.\n"
            f"## Itinerary for: {topic}\n{body}\n## Budget\nTotal estimated cost: within budget.")


def generate(messages, *, node, trace_id, user_id, model=None, max_tokens=None, use_cache=True) -> str:
    """messages: list of (role, content) tuples, role in system|human."""
    model = model or config.OPENAI_MODEL
    governance.check_model_allowed(model)
    key = cache.make_key("llm", model, config.TEMPERATURE, max_tokens, messages)

    with obs.span(node, trace_id, model=model) as sp:
        if use_cache:
            hit = cache.get("llm", key)
            if hit is not None:
                sp["cache_hit"] = True
                governance.record_usage(trace_id, user_id, node, model, 0, 0, cached=True)
                return hit
        sp["cache_hit"] = False

        if config.MOCK_MODE:
            text, in_tok, out_tok = _mock_reply(messages), 100, 200
        else:
            try:
                resp = _client(model, max_tokens).invoke(messages)
            except LLMUnavailable:
                raise
            except Exception as exc:  # noqa: BLE001
                obs.log(logging.ERROR, "llm_error", trace_id=trace_id, node=node, error=repr(exc)[:300])
                raise LLMUnavailable(f"The language model request failed: {type(exc).__name__}. Please try again.") from exc
            text = resp.content if isinstance(resp.content, str) else str(resp.content)
            usage = getattr(resp, "usage_metadata", None) or {}
            in_tok, out_tok = usage.get("input_tokens", 0), usage.get("output_tokens", 0)

        sp.update(in_tokens=in_tok, out_tokens=out_tok)
        sp["cost_usd"] = governance.record_usage(trace_id, user_id, node, model, in_tok, out_tok)
        if use_cache:
            cache.put("llm", key, text, config.TTL_LLM)
        return text
