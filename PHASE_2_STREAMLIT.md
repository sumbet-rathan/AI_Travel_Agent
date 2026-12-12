# Phase 2 — Airmail Streamlit integration

Your original Airmail UI source was inspected. This phase keeps the existing visual design and patches only integration points.

## Apply the patch
Copy `patch_app.py` into your existing project root, next to `app.py`, then run:

```powershell
python patch_app.py
```

The script creates a timestamped `app.py.backup_YYYYMMDD_HHMMSS` before writing. It checks that every expected source fragment appears exactly once; if the source differs, it stops without changing the UI.

## What it fixes
1. Adds a stable conversation ID in Streamlit session state and passes the same ID to `make_config` and `build_initial_state`.
2. Adds the `local_agent` to the agent status UI.
3. Collects `local_results` and includes them in the downloadable/saved Markdown plan.
4. Reads `state_update["final_response"]` from `final_agent`. The old UI read `messages[-1].content`, which in the upgraded backend is a completion notification rather than the report.
5. Changes the boarding-pass heading from “Ready to book” to “Ready to review”; the app does not make bookings.
6. Updates Airmail's agent count and descriptions without changing CSS, colors, layout, stamp design or typography.

## Validate
```powershell
python -m py_compile app.py main.py budget.py budget_optimizer.py tools/flight_tool.py tools/tavily_tool.py
python -m unittest discover -s tests -v
python -m streamlit run app.py
```

## Note
This patch is based on the `app.py` version supplied in the conversation. It does not execute Streamlit, contact APIs, or connect to PostgreSQL. Run it in your local project after backing up your files.
