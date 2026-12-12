# AI Travel Agent v2 (OpenAI)

## Run
```
pip install -r requirements.txt
copy .env.example .env        # then fill in your keys
streamlit run app.py
```
No Postgres? Leave `DATABASE_URL` empty and it falls back to in-memory history.

## What changed
| Area | Implementation |
|---|---|
| OpenAI | `llm.py` (ChatOpenAI). `GROK_API_KEY` is gone; use `OPENAI_API_KEY`, model via `OPENAI_MODEL`. |
| Postgres error fix | `PostgresSaver` needs a `dict_row` + `autocommit` connection. Now uses a pool configured that way. |
| Latency | Flight and Hotel agents run in parallel; timeouts and retries; per-step spans; p50/p95 report; SLO warnings. |
| Observability | JSON logs (`logs/app.jsonl`), spans + token/cost per call in `data/app.db`, trace id per run. Optional LangSmith. |
| Caching | SQLite TTL cache for flights (15 min), hotels (6 h), LLM answers (24 h). Failures are never cached. |
| Governance | Model allow-list, per-user rate limit, per-user and global daily USD caps, audit log, retention, user-id sanitising. |
| Guardrails | Input: length, prompt-injection, OpenAI moderation, travel-only topic, PII redaction. Tools: injection lines stripped, data wrapped as untrusted. Output: PII, ungrounded-link removal, structure check, disclaimer. |
| Evaluation | `pytest` (offline), `python evaluation.py --mock`, `python evaluation.py [--judge]` writes reports to `eval_reports/`. |
| MCP | `mcp_server.py` exposes `plan_trip`, `search_hotels`, `search_flights`, `ops_report`. |

## Connect to Claude (MCP)
Claude Desktop → Settings → Developer → Edit Config, add (use your real paths):
```json
{
  "mcpServers": {
    "ai-travel-agent": {
      "command": "C:\\path\\to\\AI Travel Agent\\venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\AI Travel Agent\\mcp_server.py"]
    }
  }
}
```
Restart Claude Desktop, then ask: "Use the travel agent to plan a 5-day Goa trip under 50k rupees."
Claude Code: `claude mcp add ai-travel-agent -- "C:\path\...\python.exe" "C:\path\...\mcp_server.py"`
Keys are read from the project's `.env`. A local stdio server works with Claude Desktop and Claude Code, not the claude.ai website; the website needs a remote server (`--transport streamable-http`) behind HTTPS and authentication.

## Ops
`python -c "import observability as o, governance as g, json; print(json.dumps({'latency':o.latency_report(),'usage':g.usage_report()},indent=2))"`
