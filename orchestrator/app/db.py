"""Thin Postgres access layer.

Deliberately simple (a small connection pool + raw SQL) rather than a full
ORM — the orchestrator's state model is small and stable (Section 3.4 of the
architecture doc), so an ORM would add ceremony without adding safety here.
"""
import contextlib
import psycopg2
import psycopg2.extras
import psycopg2.pool

from app.config import DATABASE_URL

psycopg2.extras.register_uuid()

_pool = psycopg2.pool.SimpleConnectionPool(1, 10, dsn=DATABASE_URL)


@contextlib.contextmanager
def get_conn():
    conn = _pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _pool.putconn(conn)


@contextlib.contextmanager
def get_cursor():
    with get_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            yield cur
        finally:
            cur.close()


def Json(value):
    return psycopg2.extras.Json(value)
