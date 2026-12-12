# AI Travel Agent — Accuracy Upgrade (Hybrid mode)

## What changes
- Keeps the existing Streamlit Airmail UI. The existing public backend contract remains:
  `app`, `build_initial_state`, `make_config`, `run_trip`, and `save_plan`.
- Replaces free-form expense extraction with strict numeric budget calculation.
- Keeps AviationStack schedule records separate from fares and booking inventory.
- Makes demo flight fixtures opt-in and visibly synthetic.
- Searches hotel/property pages separately from travel-package articles.
- Adds a local research node for attractions and food.
- Uses one structured JSON itinerary-generation call, validates source URLs, then assembles the final report deterministically.
- Keeps the existing LangGraph PostgreSQL checkpointer setup.

## Replace/add files
Back up your project first. From this bundle:
1. Replace project-root `main.py`.
2. Replace project-root `budget.py`.
3. Replace `tools/flight_tool.py`.
4. Replace `tools/tavily_tool.py`.
5. Add `budget_optimizer.py`.
6. Copy the `tests/` folder.
7. Keep `app.py`, `llm.py`, `config.py`, `cache.py`, `governance.py`, `guardrails.py`, and `observability.py` unchanged initially.

## Environment variables
Keep your existing `.env` values. Confirm these exist:
- `OPENAI_API_KEY`
- `AVIATIONSTACK_API_KEY`
- `TAVILY_API_KEY`
- `DATABASE_URL`
- `MOCK_MODE=false`
- `REQUIRE_POSTGRES=true` if PostgreSQL must be mandatory
- `TOOL_TIMEOUT_S=15`

Optional:
- `ENABLE_DEMO_FLIGHTS=false` (default). Set to `true` only when you explicitly want synthetic demo records displayed. They are not real flights and are not bookable.

Do not paste API keys into source files or screenshots.

## Streamlit compatibility patch
The Airmail UI can stay as-is. In its generate block, create one session conversation id and pass it to BOTH functions:
```python
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = uuid.uuid4().hex
conversation_id = st.session_state.conversation_id

graph_config = make_config(thread_id, conversation_id)
init_state = build_initial_state(user_query, thread_id, conversation_id)
```
Inside `app.stream`, pass `config=graph_config` (not `config=config`).

The current UI may read `state["flight_results"]`, `state["hotel_results"]`, `state["itinerary"]`, and `state["final_response"]`; those fields remain available. New structured fields are additive.

## Install and test
From the project root with the virtual environment activated:
```powershell
python -m pip install requests
python -m py_compile main.py budget.py budget_optimizer.py tools/flight_tool.py tools/tavily_tool.py
python -m unittest discover -s tests -v
python -m streamlit run app.py
```

## Accuracy semantics
- `live_schedule_record`: provider returned a schedule record; not a fare, seat inventory or confirmed booking.
- `live_unavailable`: provider failed, was rate-limited, or credentials/plan do not permit the request.
- `demo_fixture`: synthetic test data. Never book it.
- Tavily results: research links, not confirmed room availability or prices.
- A price range is not converted into a single expense.
- Unknown categories remain unknown. A partial subtotal is not presented as a complete trip total.
- The budget policy is flexible: over-budget trips receive suggestions, not fabricated cheaper quotes.

## Important integration note
This bundle is syntax-tested and its isolated unit tests are intended to run without calling external APIs. A full integration test still requires your local `.env`, installed project dependencies, and reachable PostgreSQL/Tavily/AviationStack/OpenAI services.
