
"""
PostgreSQL storage layer for AI Travel Agent.

Responsibilities:
- PostgreSQL connection pooling
- Database health checks
- Transaction management
- Travel data persistence
- Search history
- User travel preferences

SQLite remains responsible for cache, metrics,
governance and audit logging.
"""

import threading
from contextlib import contextmanager

import config

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


# =====================================================
# 1. CONNECTION POOL CONFIGURATION
# =====================================================

_pool = None
_pool_lock = threading.Lock()


def get_pool():
    """
    Create the PostgreSQL connection pool once
    and reuse it throughout the application.
    """

    global _pool

    if not config.DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured")

    with _pool_lock:

        if _pool is None:

            _pool = ConnectionPool(
                conninfo=config.DATABASE_URL,
                min_size=1,
                max_size=10,
                timeout=10,
                kwargs={
                    "row_factory": dict_row
                },
                open=False
            )

            _pool.open(wait=True)

        return _pool


# =====================================================
# 2. CONNECTION MANAGEMENT
# =====================================================

@contextmanager
def get_connection():
    """
    Borrow a connection from the pool.

    Automatically commits on success
    and rolls back on exceptions.
    """

    pool = get_pool()

    with pool.connection() as conn:
        yield conn


# =====================================================
# 3. DATABASE HEALTH CHECK
# =====================================================

def health_check():
    """
    Verify PostgreSQL connectivity.
    """

    try:

        with get_connection() as conn:

            result = conn.execute(
                """
                SELECT
                    current_database() AS database,
                    current_user AS user,
                    version() AS version
                """
            ).fetchone()

            return {
                "status": "healthy",
                **result
            }

    except Exception as exc:

        return {
            "status": "unhealthy",
            "error": str(exc)
        }


# =====================================================
# 4. GENERIC SQL EXECUTION
# =====================================================

def execute(sql, params=()):
    """
    Execute INSERT, UPDATE, DELETE or SELECT.

    SELECT and RETURNING queries return dictionaries.
    Other statements return the affected row count.
    """

    with get_connection() as conn:

        with conn.cursor() as cur:

            cur.execute(sql, params)

            if cur.description:
                return cur.fetchall()

            return cur.rowcount


def fetch_one(sql, params=()):
    """
    Fetch one database record.
    """

    with get_connection() as conn:

        return conn.execute(
            sql,
            params
        ).fetchone()


def fetch_all(sql, params=()):
    """
    Fetch all database records.
    """

    with get_connection() as conn:

        return conn.execute(
            sql,
            params
        ).fetchall()


# =====================================================
# 5. DATABASE SCHEMA
# =====================================================

SCHEMA = [

    """
    CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        email TEXT UNIQUE,
        created_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS travel_preferences (
        user_id TEXT PRIMARY KEY,
        preferences JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS travel_plans (
        plan_id BIGSERIAL PRIMARY KEY,
        user_id TEXT,
        title TEXT NOT NULL,
        origin TEXT,
        destination TEXT,
        start_date DATE,
        end_date DATE,
        status TEXT DEFAULT 'draft',
        itinerary JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS search_history (
        search_id BIGSERIAL PRIMARY KEY,
        user_id TEXT,
        search_type TEXT NOT NULL,
        query JSONB DEFAULT '{}'::jsonb,
        results JSONB DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_travel_plans_user
    ON travel_plans(user_id)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_search_history_user
    ON search_history(user_id, created_at DESC)
    """
]


# =====================================================
# 6. INITIALIZE DATABASE
# =====================================================

def init_db():
    """
    Create application tables if they don't exist.
    """

    with get_connection() as conn:

        for statement in SCHEMA:
            conn.execute(statement)

    return {
        "status": "success",
        "message": "PostgreSQL schema initialized"
    }


# =====================================================
# 7. SAVE TRAVEL PREFERENCES
# =====================================================

def save_preferences(user_id, preferences):
    """
    Insert or update user travel preferences.

    preferences must be a Python dictionary.
    """

    from psycopg.types.json import Jsonb

    execute(
        """
        INSERT INTO travel_preferences (
            user_id,
            preferences,
            updated_at
        )
        VALUES (%s, %s, NOW())

        ON CONFLICT (user_id)
        DO UPDATE SET
            preferences = EXCLUDED.preferences,
            updated_at = NOW()
        """,
        (
            user_id,
            Jsonb(preferences)
        )
    )


# =====================================================
# 8. RETRIEVE TRAVEL PREFERENCES
# =====================================================

def get_preferences(user_id):

    return fetch_one(
        """
        SELECT user_id, preferences, updated_at
        FROM travel_preferences
        WHERE user_id = %s
        """,
        (user_id,)
    )


# =====================================================
# 9. CLOSE CONNECTION POOL
# =====================================================

def close_pool():
    """
    Close all pooled connections.

    Call during application shutdown.
    """

    global _pool

    with _pool_lock:

        if _pool is not None:

            _pool.close()
            _pool = None
