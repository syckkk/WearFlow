"""SQLite persistence for workflows, event log, and chat history."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Optional


class Database:
    def __init__(self, path: str = "data/wearflow.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS workflows (
                    id TEXT PRIMARY KEY,
                    data TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workflow_id TEXT,
                    type TEXT NOT NULL,
                    message TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workflow_id TEXT,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    kind TEXT DEFAULT 'chat',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def upsert_workflow(self, workflow: dict[str, Any]) -> None:
        data = json.dumps(workflow, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO workflows (id, data, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    data = excluded.data,
                    updated_at = excluded.updated_at
                """,
                (workflow["id"], data, workflow["created_at"], workflow.get("updated_at", workflow["created_at"])),
            )
            self._conn.commit()

    def get_workflow(self, workflow_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute("SELECT data FROM workflows WHERE id = ?", (workflow_id,)).fetchone()
        return json.loads(row["data"]) if row else None

    def get_active_workflows(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT data FROM workflows
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [json.loads(row["data"]) for row in rows]

    def set_current_workflow(self, workflow_id: Optional[str]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO meta (key, value) VALUES ('current_workflow_id', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (workflow_id or "",),
            )
            self._conn.commit()

    def get_current_workflow_id(self) -> Optional[str]:
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key = 'current_workflow_id'"
        ).fetchone()
        value = row["value"] if row else ""
        return value or None

    def add_event(self, workflow_id: Optional[str], event_type: str, message: str = "") -> None:
        from backend.models import now_iso

        with self._lock:
            self._conn.execute(
                "INSERT INTO events (workflow_id, type, message, created_at) VALUES (?, ?, ?, ?)",
                (workflow_id, event_type, message, now_iso()),
            )
            self._conn.commit()

    def get_events(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT id, workflow_id, type, message, created_at
            FROM events
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def add_message(
        self,
        workflow_id: Optional[str],
        role: str,
        text: str,
        kind: str = "chat",
    ) -> None:
        from backend.models import now_iso

        with self._lock:
            self._conn.execute(
                """
                INSERT INTO messages (workflow_id, role, text, kind, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (workflow_id, role, text, kind, now_iso()),
            )
            self._conn.commit()

    def get_messages(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT id, workflow_id, role, text, kind, created_at
            FROM messages
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return list(reversed([dict(row) for row in rows]))

    def close(self) -> None:
        with self._lock:
            self._conn.close()
