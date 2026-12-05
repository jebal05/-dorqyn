"""Journal public des plans d'analyse, avec leur issue quand elle est connue."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.textfmt import paris_stamp

_EXTRA_COLUMNS = {
    "origin": "TEXT NOT NULL DEFAULT 'chat'",
    "outcome": "TEXT",
    "r_result": "REAL",
    "outcome_note": "TEXT",
    "resolved_at": "TEXT",
    "follow_until": "TEXT",
    "is_demo": "INTEGER NOT NULL DEFAULT 0",
}


class Journal:
    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profil_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    payload TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_messages_profil
                    ON messages(profil_id, id);

                CREATE TABLE IF NOT EXISTS analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profil_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    score TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    order_type TEXT NOT NULL,
                    entry REAL NOT NULL,
                    stop_loss REAL NOT NULL,
                    take_profit REAL NOT NULL,
                    lot REAL NOT NULL,
                    risk_eur REAL NOT NULL,
                    r_multiple REAL NOT NULL,
                    reason TEXT NOT NULL,
                    source TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    origin TEXT NOT NULL DEFAULT 'chat',
                    outcome TEXT,
                    r_result REAL,
                    outcome_note TEXT,
                    resolved_at TEXT,
                    follow_until TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_analyses_profil
                    ON analyses(profil_id, id);
                CREATE INDEX IF NOT EXISTS idx_analyses_public
                    ON analyses(created_at);
                """
            )
            existing = {row[1] for row in conn.execute("PRAGMA table_info(analyses)")}
            for name, decl in _EXTRA_COLUMNS.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE analyses ADD COLUMN {name} {decl}")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def add_message(
        self,
        profil_id: str,
        role: str,
        text: str,
        payload: dict | None = None,
        created_at: datetime | None = None,
    ) -> dict:
        moment = created_at or datetime.now(timezone.utc)
        stamp = moment.astimezone(timezone.utc).isoformat()
        blob = json.dumps(payload, ensure_ascii=False) if payload else None
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (profil_id, created_at, role, text, payload)
                VALUES (?, ?, ?, ?, ?)
                """,
                (profil_id, stamp, role, text, blob),
            )
            message_id = int(cur.lastrowid)
        return self._message_row(message_id, stamp, role, text, payload)

    def add_analysis(
        self,
        profil_id: str,
        plan: dict,
        created_at: datetime | None = None,
        *,
        origin: str = "chat",
        outcome: str | None = None,
        r_result: float | None = None,
        outcome_note: str | None = None,
    ) -> int:
        moment = created_at or datetime.now(timezone.utc)
        stamp = moment.astimezone(timezone.utc).isoformat()
        is_demo = 1 if plan.get("is_demo") else 0
        if outcome is None:
            outcome = "non_suivi" if is_demo else "en_cours"
        follow_until = plan.get("expiry")
        payload = dict(plan)
        payload["origin"] = origin
        payload["outcome"] = outcome
        payload["r_result"] = r_result
        payload["outcome_note"] = outcome_note
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO analyses (
                    profil_id, created_at, timeframe, score, direction, order_type,
                    entry, stop_loss, take_profit, lot, risk_eur, r_multiple,
                    reason, source, payload, origin, outcome, r_result,
                    outcome_note, follow_until, is_demo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profil_id,
                    stamp,
                    plan["timeframe"],
                    plan["score"],
                    plan["direction"],
                    plan["order_type"],
                    plan["entry"],
                    plan["stop_loss"],
                    plan["take_profit"],
                    plan["lot"],
                    plan["risk_eur"],
                    plan["r_multiple"],
                    plan["reason"],
                    plan.get("source_label") or plan.get("source") or "",
                    json.dumps(payload, ensure_ascii=False),
                    origin,
                    outcome,
                    r_result,
                    outcome_note,
                    follow_until,
                    is_demo,
                ),
            )
            return int(cur.lastrowid)

    def set_outcome(
        self,
        analysis_id: int,
        *,
        outcome: str,
        r_result: float | None,
        note: str,
        resolved_at: datetime | None,
    ) -> None:
        stamp = resolved_at.astimezone(timezone.utc).isoformat() if resolved_at else None
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT payload FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
            payload = json.loads(row["payload"]) if row and row["payload"] else {}
            payload["outcome"] = outcome
            payload["r_result"] = r_result
            payload["outcome_note"] = note
            conn.execute(
                """
                UPDATE analyses
                SET outcome = ?, r_result = ?, outcome_note = ?, resolved_at = ?, payload = ?
                WHERE id = ?
                """,
                (outcome, r_result, note, stamp, json.dumps(payload, ensure_ascii=False), analysis_id),
            )

    def messages(self, profil_id: str, limit: int = 80) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, role, text, payload
                FROM messages WHERE profil_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (profil_id, limit),
            ).fetchall()
        items = [self._from_message(row) for row in rows]
        items.reverse()
        return items

    def analyses(self, profil_id: str, limit: int = 200) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM analyses WHERE profil_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (profil_id, limit),
            ).fetchall()
        return [self._analysis_row(row) for row in rows]

    def public(self, limit: int = 300) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM analyses
                ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._analysis_row(row) for row in rows]

    def unresolved(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM analyses
                WHERE is_demo = 0 AND outcome = 'en_cours'
                ORDER BY created_at ASC
                """
            ).fetchall()
        return [self._analysis_row(row) for row in rows]

    def count_origin(self, origin: str) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM analyses WHERE origin = ?",
                (origin,),
            ).fetchone()
        return int(row["n"])

    def delete_origin(self, origin: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM analyses WHERE origin = ?", (origin,))

    def _analysis_row(self, row: sqlite3.Row) -> dict:
        moment = datetime.fromisoformat(row["created_at"])
        follow = row["follow_until"]
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "created_at_paris": paris_stamp(moment),
            "timeframe": row["timeframe"],
            "score": row["score"],
            "direction": row["direction"],
            "order_type": row["order_type"],
            "entry": row["entry"],
            "stop_loss": row["stop_loss"],
            "take_profit": row["take_profit"],
            "lot": row["lot"],
            "risk_eur": row["risk_eur"],
            "r_multiple": row["r_multiple"],
            "reason": row["reason"],
            "source": row["source"],
            "origin": row["origin"],
            "outcome": row["outcome"],
            "r_result": row["r_result"],
            "outcome_note": row["outcome_note"],
            "follow_until": follow,
            "is_demo": bool(row["is_demo"]),
        }

    def _message_row(self, message_id, stamp, role, text, payload) -> dict:
        moment = datetime.fromisoformat(stamp)
        return {
            "id": message_id,
            "role": role,
            "text": text,
            "plan": (payload or {}).get("plan") if payload else None,
            "created_at": stamp,
            "created_at_paris": paris_stamp(moment),
        }

    def _from_message(self, row: sqlite3.Row) -> dict:
        payload = json.loads(row["payload"]) if row["payload"] else None
        moment = datetime.fromisoformat(row["created_at"])
        plan = payload.get("plan") if isinstance(payload, dict) else None
        return {
            "id": row["id"],
            "role": row["role"],
            "text": row["text"],
            "plan": plan,
            "created_at": row["created_at"],
            "created_at_paris": paris_stamp(moment),
        }
