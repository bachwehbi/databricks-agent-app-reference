"""Lakebase (managed Postgres) as the agent's conversation memory.

Connection uses short-lived OAuth credentials minted by the App's service principal
via the Databricks SDK — no static DB password anywhere. The Lakebase instance itself
is provisioned by the SAME bundle (see databricks.yml -> database_instances), so the
app and its state store ship and version together (Q2 / Q7).

Designed to DEGRADE GRACEFULLY: if the DB env vars are absent (e.g. local dev) or the
instance is unreachable, the app falls back to in-process memory and keeps serving.
"""
from __future__ import annotations

import os
import uuid
import contextlib
from typing import Optional

import psycopg
from databricks.sdk import WorkspaceClient

DB_INSTANCE = os.environ.get("LAKEBASE_INSTANCE_NAME")  # injected via app.yaml
DB_NAME = os.environ.get("LAKEBASE_DATABASE", "databricks_postgres")

_w = WorkspaceClient()

# In-process fallback so the reference always runs.
_fallback: dict[str, list[dict]] = {}


@contextlib.contextmanager
def _connect():
    """Yield a psycopg connection authenticated with a fresh Lakebase OAuth token."""
    instance = _w.database.get_database_instance(name=DB_INSTANCE)
    cred = _w.database.generate_database_credential(
        request_id=str(uuid.uuid4()), instance_names=[DB_INSTANCE]
    )
    conn = psycopg.connect(
        host=instance.read_write_dns,
        dbname=DB_NAME,
        user=_w.current_user.me().user_name,
        password=cred.token,
        sslmode="require",
        port=5432,
        autocommit=True,
    )
    try:
        yield conn
    finally:
        conn.close()


def init() -> bool:
    """Create the messages table if Lakebase is configured/reachable. Returns availability."""
    if not DB_INSTANCE:
        return False
    try:
        with _connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation (
                    session_id TEXT NOT NULL,
                    turn       INT  NOT NULL,
                    role       TEXT NOT NULL,
                    content    TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT now(),
                    PRIMARY KEY (session_id, turn)
                )
                """
            )
        return True
    except Exception as e:  # noqa: BLE001 — degrade, don't crash the app on boot
        print(f"[db] Lakebase unavailable, using in-process memory: {e}")
        return False


def load_history(session_id: str, limit: int = 10) -> list[dict]:
    if not DB_INSTANCE:
        return _fallback.get(session_id, [])[-limit:]
    try:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT role, content FROM conversation "
                "WHERE session_id = %s ORDER BY turn DESC LIMIT %s",
                (session_id, limit),
            ).fetchall()
        return [{"role": r, "content": c} for r, c in reversed(rows)]
    except Exception:  # noqa: BLE001
        return _fallback.get(session_id, [])[-limit:]


def append(session_id: str, role: str, content: str) -> None:
    mem = _fallback.setdefault(session_id, [])
    turn = len(mem)
    mem.append({"role": role, "content": content})
    if not DB_INSTANCE:
        return
    with contextlib.suppress(Exception):
        with _connect() as conn:
            conn.execute(
                "INSERT INTO conversation (session_id, turn, role, content) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (session_id, turn, role, content),
            )
