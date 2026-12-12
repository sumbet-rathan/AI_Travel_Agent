
"""
LangGraph PostgreSQL Checkpointer
Persistent conversation state for AI Travel Agent.
"""

from contextlib import contextmanager

import config

from psycopg_pool import ConnectionPool
from langgraph.checkpoint.postgres import PostgresSaver


@contextmanager
def get_checkpointer():
    """
    Create and manage PostgreSQL-backed
    LangGraph checkpoint storage.
    """

    if not config.DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured")

    pool = ConnectionPool(
        conninfo=config.DATABASE_URL,
        min_size=1,
        max_size=5,
        kwargs={
            "autocommit": True
        },
        open=False
    )

    try:
        pool.open(wait=True)

        with pool.connection() as conn:
            checkpointer = PostgresSaver(conn)
            checkpointer.setup()

        yield checkpointer

    finally:
        pool.close()
