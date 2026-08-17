# database.py — Central PostgreSQL connection module
# All modules import helpers from here. No SQLite anywhere.

import os
import psycopg2
import psycopg2.extras
from psycopg2.pool import ThreadedConnectionPool
from flask import g

DB_CONFIG = {
    "host":     os.getenv("DB_HOST",     "localhost"),
    "port":     os.getenv("DB_PORT",     "5432"),
    "database": os.getenv("DB_NAME",     "payrollpro"),
    "user":     os.getenv("DB_USER",     "payroll_app"),
    "password": os.getenv("DB_PASSWORD", "PayrollApp@2025"),
}

_pool: ThreadedConnectionPool = None


def init_connection_pool():
    global _pool
    _pool = ThreadedConnectionPool(minconn=2, maxconn=10, **DB_CONFIG)
    print("[DB] PostgreSQL connection pool created")


def get_db():
    if "db" not in g:
        conn = _pool.getconn()
        conn.autocommit = False
        g.db = conn
    return g.db


def close_db(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        _pool.putconn(conn)


def get_bg_db():
    """Standalone connection for background threads (not Flask g)."""
    conn = psycopg2.connect(**DB_CONFIG)
    conn.autocommit = False
    return conn


def db_fetchone(query: str, params=None):
    db  = get_db()
    cur = db.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute(query, params or ())
    row = cur.fetchone()
    cur.close()
    return dict(row) if row else None


def db_fetchall(query: str, params=None):
    db  = get_db()
    cur = db.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute(query, params or ())
    rows = cur.fetchall()
    cur.close()
    return [dict(r) for r in rows]


def db_execute(query: str, params=None, returning: bool = False):
    db  = get_db()
    cur = db.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute(query, params or ())
    result = None
    if returning:
        row    = cur.fetchone()
        result = dict(row) if row else None
    db.commit()
    cur.close()
    return result
