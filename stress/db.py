"""Journal du test de charge (même idée que l'appli, colonnes en plus)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.textfmt import paris_stamp


class StressJournal:
    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profil_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    symbol TEXT NOT NULL,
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
                    origin TEXT NOT NULL DEFAULT 'stress',
                    outcome TEXT,
                    r_result REAL,
                    outcome_note TEXT,
                    resolved_at TEXT,
                    follow_until TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    is_duplicate INTEGER NOT NULL DEFAULT 0,
                    max_r REAL,
                    hit_2r INTEGER NOT NULL DEFAULT 0,
                    hit_3r INTEGER NOT NULL DEFAULT 0,
                    first_touch TEXT,
                    filled INTEGER,
                    r_if_tp2 REAL,
                    r_if_tp3 REAL
                );
                CREATE INDEX IF NOT EXISTS idx_stress_open
                    ON analyses(symbol, timeframe, outcome, is_duplicate);
                CREATE INDEX IF NOT EXISTS idx_stress_created
                    ON analyses(created_at);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def add_plan(
        self,
        plan: dict,
        *,
        created_at: datetime,
        is_duplicate: bool,
        origin: str = "stress",
    ) -> int:
        stamp = created_at.astimezone(timezone.utc).isoformat()
        payload = dict(plan)
        payload["origin"] = origin
        payload["is_duplicate"] = is_duplicate
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO analyses (
                    profil_id, created_at, symbol, timeframe, score, direction, order_type,
                    entry, stop_loss, take_profit, lot, risk_eur, r_multiple,
                    reason, source, payload, origin, outcome, follow_until, is_demo,
                    is_duplicate
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'en_cours', ?, 0, ?)
                """,
                (
                    "stress",
                    stamp,
                    plan["market"],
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
                    plan.get("source_label") or "",
                    json.dumps(payload, ensure_ascii=False),
                    origin,
                    plan.get("expiry"),
                    1 if is_duplicate else 0,
                ),
            )
            return int(cur.lastrowid)

    def open_plan(self, symbol: str, timeframe: str) -> dict | None:
        """Dernier plan non dupliqué encore ouvert pour ce symbole / unité."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM analyses
                WHERE symbol = ? AND timeframe = ? AND is_duplicate = 0
                  AND (outcome = 'en_cours' OR outcome IS NULL)
                ORDER BY id DESC LIMIT 1
                """,
                (symbol, timeframe),
            ).fetchone()
        return dict(row) if row else None

    def same_as(self, open_row: dict, plan: dict, eps: float = 1e-8) -> bool:
        keys = ("direction", "order_type")
        if any(open_row[k] != plan[k] for k in keys):
            return False
        for k in ("entry", "stop_loss", "take_profit"):
            if abs(float(open_row[k]) - float(plan[k])) > eps:
                return False
        return True

    def unresolved(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM analyses
                WHERE is_demo = 0 AND outcome = 'en_cours'
                ORDER BY created_at ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def set_outcome(self, analysis_id: int, data: dict, resolved_at: datetime | None) -> None:
        stamp = resolved_at.astimezone(timezone.utc).isoformat() if resolved_at else None
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT payload FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
            payload = json.loads(row["payload"]) if row and row["payload"] else {}
            payload.update({k: data[k] for k in data})
            conn.execute(
                """
                UPDATE analyses SET
                    outcome = ?, r_result = ?, outcome_note = ?, resolved_at = ?,
                    payload = ?, max_r = ?, hit_2r = ?, hit_3r = ?, first_touch = ?,
                    filled = ?, r_if_tp2 = ?, r_if_tp3 = ?
                WHERE id = ?
                """,
                (
                    data["outcome"],
                    data.get("r_result"),
                    data.get("outcome_note"),
                    stamp,
                    json.dumps(payload, ensure_ascii=False),
                    data.get("max_r"),
                    1 if data.get("hit_2r") else 0,
                    1 if data.get("hit_3r") else 0,
                    data.get("first_touch"),
                    None if data.get("filled") is None else int(bool(data.get("filled"))),
                    data.get("r_if_tp2"),
                    data.get("r_if_tp3"),
                    analysis_id,
                ),
            )

    def counts(self) -> dict:
        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS n FROM analyses").fetchone()["n"]
            uniq = conn.execute("SELECT COUNT(*) AS n FROM analyses WHERE is_duplicate = 0").fetchone()["n"]
            dups = conn.execute("SELECT COUNT(*) AS n FROM analyses WHERE is_duplicate = 1").fetchone()["n"]
            by_sym = conn.execute(
                "SELECT symbol, COUNT(*) AS n FROM analyses GROUP BY symbol"
            ).fetchall()
        return {
            "total": int(total),
            "unique": int(uniq),
            "duplicates": int(dups),
            "by_symbol": {r["symbol"]: int(r["n"]) for r in by_sym},
        }

    def recent(self, limit: int = 8) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, created_at, symbol, timeframe, score, direction, outcome, is_duplicate FROM analyses ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            moment = datetime.fromisoformat(r["created_at"])
            out.append({**dict(r), "created_at_paris": paris_stamp(moment)})
        return out
