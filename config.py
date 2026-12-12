"""Central configuration. Every knob can be overridden from .env."""
import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Load .env from the project directory explicitly
load_dotenv(dotenv_path=os.path.join(BASE_DIR, ".env"))


def _f(name, default):
    return float(os.getenv(name, default))


def _i(name, default):
    return int(os.getenv(name, default))


def _b(name, default="0"):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ---- Keys / infra ----------------------------------------------------------
# ---- Keys / infra ----------------------------------------------------------

# OpenAI
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Travel APIs
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
AVIATIONSTACK_API_KEY = os.getenv("AVIATIONSTACK_API_KEY")

# Database
DATABASE_URL = os.getenv("DATABASE_URL")  # optional: falls back to in-memory checkpoints
REQUIRE_POSTGRES = _b("REQUIRE_POSTGRES") # True = crash instead of falling back
MOCK_MODE = _b("MOCK_MODE")               # True = no network / no OpenAI (tests, demos)

DB_PATH = os.getenv(
    "APP_DB_PATH",
    os.path.join(BASE_DIR, "data", "app.db")
)

LOG_DIR = os.path.join(BASE_DIR, "logs")

# LangSmith observability (optional)
LANGSMITH_TRACING = _b("LANGSMITH_TRACING")
LANGSMITH_API_KEY = os.getenv("LANGSMITH_API_KEY")

# ---- Model -----------------------------------------------------------------
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
GUARD_MODEL = os.getenv("GUARD_MODEL", OPENAI_MODEL)        # cheap topic classifier
JUDGE_MODEL = os.getenv("JUDGE_MODEL", OPENAI_MODEL)        # evaluation judge
ALLOWED_MODELS = {m.strip() for m in os.getenv("ALLOWED_MODELS", f"{OPENAI_MODEL},{GUARD_MODEL},{JUDGE_MODEL}").split(",") if m.strip()}
TEMPERATURE = _f("LLM_TEMPERATURE", 0.3)
LLM_TIMEOUT_S = _f("LLM_TIMEOUT_S", 60)
LLM_MAX_RETRIES = _i("LLM_MAX_RETRIES", 3)
MAX_TOKENS_ITINERARY = _i("MAX_TOKENS_ITINERARY", 1800)
MAX_TOKENS_FINAL = _i("MAX_TOKENS_FINAL", 2200)

# USD per 1M tokens (input, output). Verify against OpenAI's pricing page and edit.
PRICING = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
}

# ---- Caching (seconds) -----------------------------------------------------
CACHE_ENABLED = _b("CACHE_ENABLED", "1")
TTL_FLIGHTS = _i("TTL_FLIGHTS", 15 * 60)
TTL_HOTELS = _i("TTL_HOTELS", 6 * 3600)
TTL_LLM = _i("TTL_LLM", 24 * 3600)
TTL_GUARD = _i("TTL_GUARD", 7 * 24 * 3600)

# ---- Latency SLOs (ms per span) -------------------------------------------
SLO_MS = {
    "guard_input": 3000, "flight_agent": 8000, "hotel_agent": 8000,
    "itinerary_agent": 30000, "final_agent": 30000, "request": 60000,
}
TOOL_TIMEOUT_S = _f("TOOL_TIMEOUT_S", 10)

# ---- Guardrails ------------------------------------------------------------
MAX_QUERY_CHARS = _i("MAX_QUERY_CHARS", 1000)
GUARD_USE_MODERATION = _b("GUARD_USE_MODERATION", "1")      # OpenAI moderation endpoint
GUARD_USE_LLM_TOPIC = _b("GUARD_USE_LLM_TOPIC", "1")        # only runs if keywords don't match
GUARD_FAIL_CLOSED = _b("GUARD_FAIL_CLOSED", "0")            # moderation outage -> block?

# ---- Governance ------------------------------------------------------------
MAX_REQ_PER_HOUR = _i("MAX_REQ_PER_HOUR", 10)
USER_DAILY_BUDGET_USD = _f("USER_DAILY_BUDGET_USD", 1.00)
GLOBAL_DAILY_BUDGET_USD = _f("GLOBAL_DAILY_BUDGET_USD", 10.00)
AUDIT_RETENTION_DAYS = _i("AUDIT_RETENTION_DAYS", 30)
