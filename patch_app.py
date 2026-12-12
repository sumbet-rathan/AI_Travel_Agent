from pathlib import Path
from datetime import datetime
import shutil

path = Path("app.py")
if not path.exists():
    raise SystemExit("app.py was not found. Run this script from your project root.")

source = path.read_text(encoding="utf-8")
original = source

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Patch stopped safely: expected exactly one match for {label}, found {count}. "
            "Your app.py differs from the inspected version; no changes were written."
        )
    source = source.replace(old, new, 1)

replace_once(
    'import time\nfrom main import app, build_initial_state, make_config',
    'import time\nimport uuid\nfrom main import app, build_initial_state, make_config',
    "uuid import",
)

replace_once(
'''    "hotel_agent":     ("🏨", "Hotel Agent"),
    "itinerary_agent": ("🗓️", "Itinerary Agent"),''',
'''    "hotel_agent":     ("🏨", "Hotel Research Agent"),
    "local_agent":     ("📍", "Attractions & Food Research Agent"),
    "itinerary_agent": ("🗓️", "Itinerary Agent"),''',
    "agent metadata",
)

replace_once(
'''        "<div class='stop'><b>Flight agent</b><small>Finds routes and fares</small></div>"
        "<div class='stop'><b>Hotel agent</b><small>Shortlists places to stay</small></div>"
        "<div class='stop'><b>Itinerary agent</b><small>Lays out each day</small></div>"''',
'''        "<div class='stop'><b>Flight agent</b><small>Checks schedule records; fares may be unavailable</small></div>"
        "<div class='stop'><b>Hotel research agent</b><small>Finds property-specific research links</small></div>"
        "<div class='stop'><b>Local research agent</b><small>Finds attractions, restaurants and visitor sources</small></div>"
        "<div class='stop'><b>Itinerary agent</b><small>Builds and validates each day</small></div>"''',
    "route board",
)

replace_once(
    '<div class="postmark"><small>4 AGENTS</small><b>1</b><small>PLAN</small></div>',
    '<div class="postmark"><small>5 AGENTS</small><b>1</b><small>PLAN</small></div>',
    "hero agent count",
)

replace_once(
    'Four agents check flights, hotels ',
    'Five agents research flights, hotels ',
    "hero agent description",
)

replace_once(
'''    else:
        config = make_config(thread_id)
        init_state = build_initial_state(user_query, thread_id)
        trace_id = init_state["trace_id"]''',
'''    else:
        # Reset the conversation when the sidebar user ID changes.
        if st.session_state.get("active_user_id") != thread_id:
            st.session_state["active_user_id"] = thread_id
            st.session_state["conversation_id"] = uuid.uuid4().hex

        conversation_id = st.session_state["conversation_id"]
        graph_config = make_config(thread_id, conversation_id)
        init_state = build_initial_state(
            user_query,
            thread_id,
            conversation_id
        )
        trace_id = init_state["trace_id"]''',
    "stable conversation configuration",
)

replace_once(
    'yield from app.stream(init_state, config=config, stream_mode="updates")',
    'yield from app.stream(init_state, config=graph_config, stream_mode="updates")',
    "graph stream config",
)

replace_once(
'''        collected = {"flight_results": "", "hotel_results": "",
                     "itinerary": "", "final_response": "", "llm_calls": 0}''',
'''        collected = {
            "flight_results": "",
            "hotel_results": "",
            "local_results": "",
            "itinerary": "",
            "final_response": "",
            "llm_calls": 0,
        }''',
    "collected output fields",
)

replace_once(
'''                    elif node_name == "hotel_agent":
                        text = state_update.get("hotel_results", "")
                        collected["hotel_results"] = text
                        st.markdown(text or "_No hotel data returned._")

                    elif node_name == "itinerary_agent":''',
'''                    elif node_name == "hotel_agent":
                        text = state_update.get("hotel_results", "")
                        collected["hotel_results"] = text
                        st.markdown(text or "_No hotel research returned._")

                    elif node_name == "local_agent":
                        text = state_update.get("local_results", "")
                        collected["local_results"] = text
                        st.markdown(text or "_No local research returned._")

                    elif node_name == "itinerary_agent":''',
    "local agent stream branch",
)

replace_once(
'''                    elif node_name == "final_agent":
                        msgs = state_update.get("messages", [])
                        text = msgs[-1].content if msgs else ""
                        collected["final_response"] = text
                        st.markdown(text or "_No final response._")''',
'''                    elif node_name == "final_agent":
                        # final_agent stores the report in final_response.
                        # messages[-1] is only a completion notification.
                        text = state_update.get("final_response", "")
                        if not text:
                            msgs = state_update.get("messages", [])
                            text = msgs[-1].content if msgs else ""
                        collected["final_response"] = text
                        st.markdown(text or "_No final response._")''',
    "final response extraction",
)

replace_once('<b>Ready to book</b>', '<b>Ready to review</b>', "booking claim correction")

replace_once(
'''## 🏨 Hotel Information
{collected['hotel_results'] or 'N/A'}

---

## 🗓️ Itinerary''',
'''## 🏨 Hotel Research
{collected['hotel_results'] or 'N/A'}

---

## 📍 Attractions and Food Research
{collected['local_results'] or 'N/A'}

---

## 🗓️ Itinerary''',
    "saved report local research",
)

if source == original:
    raise SystemExit("No changes were necessary; app.py was left untouched.")

backup = path.with_name(f"app.py.backup_{datetime.now():%Y%m%d_%H%M%S}")
shutil.copy2(path, backup)
path.write_text(source, encoding="utf-8")
print(f"Updated: {path}")
print(f"Backup:  {backup}")
print("Airmail CSS/layout preserved. UI now handles local research, stable conversation IDs, and final_response correctly.")
