# ✈️ AI Travel Agent v2

A production-minded, multi-agent travel planner built with **LangGraph** and **OpenAI**. Describe a trip in plain English and the system fetches flight data, shortlists hotels, builds a day-by-day itinerary, validates the budget in code, and returns one final plan. It ships with caching, guardrails, governance, observability, an evaluation harness, and an **MCP server** so it can be used directly from Claude Desktop and Claude Code.

> Example request: *"Plan a complete 7-day Japan trip from Mumbai including flights, hotels and sightseeing under ₹2 lakhs"*

---

## Table of Contents

1. [Business Problem](#business-problem)
2. [Problem Statement](#problem-statement)
3. [Solution Overview](#solution-overview)
4. [Features](#features)
5. [Architecture](#architecture)
6. [Tech Stack](#tech-stack)
7. [Project Structure](#project-structure)
8. [Getting Started](#getting-started)
9. [Configuration](#configuration)
10. [Usage](#usage)
11. [Connect to Claude (MCP)](#connect-to-claude-mcp)
12. [Guardrails and Governance](#guardrails-and-governance)
13. [Observability and Ops](#observability-and-ops)
14. [Testing and Evaluation](#testing-and-evaluation)
15. [What Changed from v1](#what-changed-from-v1)
16. [Known Limitations](#known-limitations)
17. [Roadmap](#roadmap)
18. [Author](#author)

---

## Business Problem

Planning a trip is slow, fragmented and error-prone.

**For travellers**
- Planning means juggling flight search sites, hotel aggregators, travel blogs and budget spreadsheets, which often takes hours or days.
- Budgets are frequently underestimated because flights, stays, food, local transport and entry fees are priced in different places.
- Generic AI chatbots give plausible-sounding but unverified answers: invented prices, broken links and unrealistic routes.

**For travel businesses (agencies, OTAs, concierge services)**
- Manual itinerary creation is labour-intensive and does not scale with demand.
- Response times are slow and plan quality depends on the individual agent.
- Adding LLMs introduces new operational risks: unpredictable cost, high latency, hallucinated content, leakage of personal data, prompt-injection attacks and no audit trail.

**The opportunity:** an automated planner that is fast, budget-aware and trustworthy enough to be used in a real product, not just a demo.

---

## Problem Statement

> Design and build a production-ready AI travel agent that converts a free-text trip request into a complete, budget-validated travel plan (flights, hotels, itinerary and cost breakdown) within an acceptable response time, while keeping outputs grounded and safe, usage cost-controlled, and every run observable and measurable.

### Objectives

1. **Understand natural language:** accept requests containing origin, destination, duration, number of travellers, budget and preferences.
2. **Produce a complete plan:** flights, hotel options, a day-by-day itinerary and a budget breakdown.
3. **Validate the budget deterministically:** totals are computed in Python, not by the LLM, and each plan is flagged as within or over budget.
4. **Be fast:** run independent steps (flight and hotel search) in parallel, with timeouts, retries and caching.
5. **Be safe:** block prompt injection, off-topic requests and PII exposure on input, in tool data and on output.
6. **Control cost and usage:** model allow-list, per-user rate limits and daily USD caps.
7. **Be observable:** structured logs, traces, token and cost tracking, and latency percentiles with SLO warnings.
8. **Be measurable:** automated tests and an evaluation harness to track quality over time.
9. **Be reusable:** expose the agent as MCP tools so it works inside Claude Desktop and Claude Code.

### Success Criteria

- Every plan includes flights, hotels, an itinerary and a budget table with a clear within-budget or over-budget status.
- Prices and links shown are either sourced from tools or clearly labelled as estimates; ungrounded links are removed.
- p50 / p95 latency and per-run cost are reported and compared against defined SLOs.
- No raw PII or injected instructions pass through the pipeline unfiltered.
- Offline tests and the evaluation suite pass before changes are shipped.

### Scope

- **In scope:** trip planning, flight and hotel lookup, itinerary generation, budget validation, governance, guardrails, observability, evaluation and MCP access.
- **Out of scope:** real bookings and payments, guaranteed real-time seat or room inventory, visa and legal advice. Prices are indicative and must be verified with the provider before booking.

---

## Solution Overview

A LangGraph `StateGraph` coordinates specialised agents. The Flight and Hotel agents run **in parallel**, then the Itinerary and Final agents build on their results. Input and output guardrails wrap the pipeline, a Python step validates the budget, and every step is traced for latency, tokens and cost. Conversation state is checkpointed so a user's thread can be resumed.

---

## Features

- **Multi-agent workflow:** Flight, Hotel, Itinerary and Final agents orchestrated with LangGraph
- **Parallel execution:** Flight and Hotel agents run concurrently to cut latency
- **Live data:** flight information from AviationStack, hotel and travel research from Tavily Search
- **LLM-powered planning:** itinerary and final plan generated with OpenAI (model set via `OPENAI_MODEL`)
- **Deterministic budget check:** Python-calculated totals, cost per person and remaining budget
- **Persistent memory:** PostgreSQL checkpointing via `PostgresSaver`, with an in-memory fallback when no database is configured
- **Caching:** SQLite TTL cache for flights, hotels and LLM answers; failures are never cached
- **Guardrails:** input, tool-data and output protection
- **Governance:** model allow-list, rate limits, spend caps, audit log and retention
- **Observability:** JSON logs, spans, token and cost tracking, p50/p95 reports, optional LangSmith
- **Evaluation:** offline `pytest` suite and an evaluation script with optional LLM-as-judge
- **MCP server:** `plan_trip`, `search_hotels`, `search_flights`, `ops_report` tools for Claude
- **Streamlit UI:** live agent streaming, starter destinations and Markdown export of every plan
- **CLI mode:** run the same pipeline from the terminal

---

## Architecture

```
User request
    │
    ▼
Input guardrails ── length · prompt-injection · moderation · travel-only · PII redaction
    │
    ▼
Governance ── model allow-list · rate limit · daily USD caps
    │
    ├───────────────┬
    ▼               ▼          (run in parallel)
Flight Agent    Hotel Agent
(AviationStack) (Tavily)
    └───────┬───────┘
            ▼
     Itinerary Agent  (OpenAI)
            ▼
       Final Agent    (OpenAI)
            ▼
Budget validation (Python)
            ▼
Output guardrails ── PII · ungrounded-link removal · structure check · disclaimer
            ▼
Final plan  →  saved to travel_plans/  →  shown in UI / returned via MCP
```

| Agent | What it does | Powered by |
|-------|--------------|------------|
| **Flight Agent** | Fetches flight data (airline, departure, arrival, status) | AviationStack API |
| **Hotel Agent** | Searches for suitable hotels for the request | Tavily Search |
| **Itinerary Agent** | Builds a day-by-day itinerary from the query, flights and hotels | OpenAI LLM |
| **Final Agent** | Merges flights, hotels, itinerary and budget into one response | OpenAI LLM |

All agents share a single typed state:

```python
class TravelState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    user_query: str
    flight_results: str
    hotel_results: str
    itinerary: str
    llm_calls: int
```

---

## Tech Stack

| Layer | Tools |
|-------|-------|
| Orchestration | LangGraph, LangChain |
| LLM | OpenAI (`ChatOpenAI`) |
| Search | Tavily |
| Flight data | AviationStack |
| Memory / checkpointing | PostgreSQL, `langgraph-checkpoint-postgres`, `psycopg` (pool) |
| Caching and telemetry store | SQLite |
| Frontend | Streamlit |
| Integration | Model Context Protocol (MCP) |
| Testing | pytest |
| Config | python-dotenv |

---

## Project Structure

> Key files are listed below. Adjust to match your repository.

```
.
├── app.py                 # Streamlit UI
├── main.py                # LangGraph workflow + CLI entry point
├── llm.py                 # OpenAI client (ChatOpenAI)
├── mcp_server.py          # MCP server for Claude Desktop / Claude Code
├── observability.py       # Logging, spans, token/cost tracking, latency report
├── governance.py          # Allow-list, rate limits, spend caps, audit log
├── evaluation.py          # Evaluation runner (--mock, --judge)
├── requirements.txt
├── .env.example           # Template for environment variables
├── tools/
│   ├── flight_tool.py     # AviationStack wrapper
│   └── tavily_tool.py     # Tavily search wrapper
├── tests/                 # Offline pytest suite
├── travel_plans/          # Auto-saved plans (created at runtime)
├── eval_reports/          # Evaluation reports (created at runtime)
├── logs/                  # app.jsonl structured logs (created at runtime)
└── data/                  # app.db with spans, usage and cache (created at runtime)
```

---

## Getting Started

### Prerequisites

- Python 3.10+
- API keys for [OpenAI](https://platform.openai.com), [Tavily](https://tavily.com) and [AviationStack](https://aviationstack.com)
- PostgreSQL (optional): leave `DATABASE_URL` empty to use in-memory history

### 1. Clone and install

```bash
git clone <your-repo-url>
cd <your-repo-folder>

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
copy .env.example .env          # macOS/Linux: cp .env.example .env
```

Then fill in your keys (see [Configuration](#configuration)).

### 3. Run

**Web app**

```bash
streamlit run app.py
```

**Command line**

```bash
python main.py
```

If PostgreSQL is configured, the checkpoint tables are created automatically on first run.

---

## Configuration

Example `.env`:

```env
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=your_chosen_model
TAVILY_API_KEY=your_tavily_api_key
AVIATIONSTACK_API_KEY=your_aviationstack_api_key

# Optional: leave empty for in-memory history
DATABASE_URL=postgresql://user:password@localhost:5432/travel_db

# Optional: LangSmith tracing
# LANGSMITH_API_KEY=...
```

> `GROK_API_KEY` from v1 is no longer used. Use `OPENAI_API_KEY`. The model must be on the governance allow-list.

---

## Usage

1. Open the Streamlit app and enter a **User ID** in the sidebar. It is sanitised and used as the LangGraph `thread_id`.
2. Click a destination stamp for a starter prompt, or type your own request.
3. Click **Generate my travel plan**.
4. Watch each agent report in, then read the final plan with its budget table.
5. Download the plan as Markdown, or find it in `travel_plans/`.

---

## Connect to Claude (MCP)

The MCP server exposes four tools: `plan_trip`, `search_hotels`, `search_flights` and `ops_report`.

**Claude Desktop:** Settings → Developer → Edit Config, then add (use your real paths):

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

Restart Claude Desktop, then ask: *"Use the travel agent to plan a 5-day Goa trip under 50k rupees."*

**Claude Code:**

```bash
claude mcp add ai-travel-agent -- "C:\path\...\python.exe" "C:\path\...\mcp_server.py"
```

Keys are read from the project's `.env`. A local stdio server works with Claude Desktop and Claude Code, not the claude.ai website. The website needs a remote server (`--transport streamable-http`) behind HTTPS and authentication.

---

## Guardrails and Governance

**Input guardrails**
- Length limit
- Prompt-injection detection
- OpenAI moderation
- Travel-only topic check
- PII redaction

**Tool-data guardrails**
- Injection-like lines stripped from tool results
- Tool data wrapped and treated as untrusted content

**Output guardrails**
- PII removal
- Removal of ungrounded links
- Structure check (flights, hotels, itinerary, budget present)
- Standard disclaimer that prices are indicative

**Governance**
- Model allow-list
- Per-user rate limit
- Per-user and global daily USD caps
- Audit log and data retention
- User-ID sanitising

---

## Observability and Ops

- **Logs:** JSON logs in `logs/app.jsonl`
- **Spans:** per-step spans, token counts and cost per call stored in `data/app.db`
- **Tracing:** a trace ID per run, plus optional LangSmith
- **Reports:** p50 / p95 latency and SLO warnings

Print a latency and usage report:

```bash
python -c "import observability as o, governance as g, json; print(json.dumps({'latency':o.latency_report(),'usage':g.usage_report()},indent=2))"
```

**Caching (SQLite, TTL)**

| Cache | TTL |
|-------|-----|
| Flights | 15 minutes |
| Hotels | 6 hours |
| LLM answers | 24 hours |

Failures are never cached.

---

## Testing and Evaluation

```bash
pytest                              # offline unit tests
python evaluation.py --mock         # evaluation with mocked tools/LLM
python evaluation.py                # live evaluation
python evaluation.py --judge        # add LLM-as-judge scoring
```

Reports are written to `eval_reports/`.

---

## What Changed from v1

| Area | v1 | v2 |
|------|----|----|
| LLM | Groq (`GROK_API_KEY`) | OpenAI via `llm.py`; `OPENAI_API_KEY`, model via `OPENAI_MODEL` |
| Agent execution | Sequential | Flight and Hotel agents run in parallel |
| Postgres | `PostgresSaver` connection error | Pool configured with `dict_row` and autocommit; in-memory fallback |
| Budget | Not validated | Python-calculated validation |
| Latency | No controls | Timeouts, retries, per-step spans, p50/p95, SLO warnings |
| Observability | Basic | JSON logs, spans, token/cost tracking, trace IDs, optional LangSmith |
| Caching | None | SQLite TTL cache |
| Governance | None | Allow-list, rate limits, spend caps, audit log, retention |
| Guardrails | None | Input, tool and output guardrails |
| Evaluation | None | pytest, evaluation script, optional judge |
| Integration | Streamlit and CLI | Plus MCP server for Claude |

---

## Known Limitations

- The AviationStack free tier returns general flight listings and does not filter by route or date, so flight results are indicative, not bookable fares.
- Hotel prices and availability come from search results and can be out of date.
- The system plans trips but does not complete bookings or payments.
- Itineraries are generated by an LLM and should be checked for realistic travel times between cities.
- The local MCP server works with Claude Desktop and Claude Code only, not the claude.ai website.

---

## Roadmap

- [ ] Extract origin, destination and dates from the query and use them in the flight search
- [ ] Integrate a bookable flight and hotel pricing API
- [ ] Add currency conversion and multi-currency budgets
- [ ] Add a conversational follow-up mode ("make day 3 less busy")
- [ ] Check travel-time feasibility between stops
- [ ] Deploy on Streamlit Cloud with a hosted Postgres database
- [ ] Host the MCP server remotely (streamable-http with authentication)

---

## Author

Built by **Rathan Sumbet** as part of my data science and GenAI learning journey.
Feel free to open an issue or connect with me on LinkedIn.
