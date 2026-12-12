"""MCP server: exposes the travel agent to Claude (Claude Desktop, Claude Code, any MCP client).

Transport is stdio by default, so nothing may be printed to stdout. Logging already goes to stderr.
Every tool goes through the same guardrails, caching, governance and tracing as the app.
"""
import argparse
import json

try:                                    # mcp >= 2.0
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:                     # mcp 1.x
    from mcp.server.fastmcp import FastMCP

import governance
import guardrails
import observability as obs
from main import run_trip, save_plan
from tools.flight_tool import search_flights as _flights
from tools.tavily_tool import tavily_search as _hotels
import cache
import config

mcp = FastMCP("ai-travel-agent")


@mcp.tool()
def plan_trip(request: str, user_id: str = "claude_user") -> str:
    """Create a complete travel plan (flights, hotels, day-by-day itinerary, budget) from a plain-English request.
    Example: '7-day Japan trip from Mumbai under 2 lakh rupees, love food and temples'."""
    out = run_trip(request, user_id)
    if out["blocked"]:
        return f"Request not processed: {out['reason']}"
    path = save_plan(request, governance.sanitize_user_id(user_id), out)
    s = out["summary"]
    footer = (f"\n\n_Generated in {out['latency_s']}s, {s['llm_calls']} model calls "
              f"({s['llm_cache_hits']} cached), ${s['cost_usd']}. Saved to {path}_")
    return out["response"] + footer


def _guarded(text: str, tool: str):
    trace, user = obs.new_trace_id(), "mcp_tool"
    d = guardrails.check_input(text, trace, user)
    if not d.allowed:
        return None, f"Request not processed: {d.reason}"
    return (trace, d.clean_query), ""


@mcp.tool()
def search_hotels(destination: str, preferences: str = "") -> str:
    """Search for hotels in a destination. 'preferences' can be budget, area, style, etc."""
    ok, err = _guarded(f"hotels in {destination} {preferences}", "hotels")
    if not ok:
        return err
    try:
        text, _ = cache.cached_call("hotels", config.TTL_HOTELS, _hotels, f"Best hotels for {ok[1]}")
        return guardrails.sanitize_tool_text(text) or "No results."
    except Exception as exc:  # noqa: BLE001
        return f"Hotel search is unavailable right now ({type(exc).__name__})."


@mcp.tool()
def search_flights(route_or_query: str) -> str:
    """Look up flights (indicative live-flight data from AviationStack)."""
    ok, err = _guarded(f"flight {route_or_query}", "flights")
    if not ok:
        return err
    try:
        text, _ = cache.cached_call("flights", config.TTL_FLIGHTS, _flights, ok[1])
        return text or "No results."
    except Exception as exc:  # noqa: BLE001
        return f"Flight search is unavailable right now ({type(exc).__name__})."


@mcp.tool()
def ops_report(hours: int = 24) -> str:
    """Operational report: latency percentiles per step, spend per user, cache stats, blocked requests."""
    return json.dumps({"latency": obs.latency_report(hours), "usage": governance.usage_report(hours),
                       "cache": cache.stats()}, indent=2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--transport", default="stdio", choices=["stdio", "streamable-http"])
    mcp.run(transport=ap.parse_args().transport)
