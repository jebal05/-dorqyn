"""Issue d'un plan à partir des bougies ultérieures. Aucun ordre n'est simulé chez un courtier."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.engine.indicators import Candle


@dataclass(frozen=True)
class Outcome:
    code: str  # tp, sl, expire, en_cours
    r_result: float | None
    note: str


def resolve_outcome(
    *,
    direction: str,
    order_type: str,
    entry: float,
    stop_loss: float,
    take_profit: float,
    r_multiple: float,
    opened_at: datetime,
    follow_until: datetime,
    candles: list[Candle],
    now: datetime,
) -> Outcome:
    """Parcourt les bougies ouvertes à partir de `opened_at`, jusqu'à `follow_until`.

    Marché : le plan est considéré actif tout de suite.
    Limite / stop : il faut d'abord que le niveau d'entrée soit touché.
    """
    future = [c for c in candles if c.time >= opened_at]
    filled = order_type == "marché"
    for candle in future:
        if candle.time >= follow_until:
            break
        if not filled:
            if not _entry_touched(direction, order_type, entry, candle):
                continue
            filled = True
        hit = _exit(direction, stop_loss, take_profit, candle)
        if hit == "sl":
            return Outcome("sl", -1.0, "Stop touché avant l'objectif.")
        if hit == "tp":
            return Outcome("tp", round(float(r_multiple), 4), "Objectif touché avant le stop.")
    if now >= follow_until:
        if not filled:
            return Outcome("expire", 0.0, "Niveau d'entrée non touché avant la fin du suivi.")
        return Outcome("expire", 0.0, "Ni l'objectif ni le stop touchés pendant le suivi.")
    if not filled:
        return Outcome("en_cours", None, "En attente du niveau d'entrée.")
    return Outcome("en_cours", None, "Niveau touché, objectif et stop pas encore atteints.")


def _entry_touched(direction: str, order_type: str, entry: float, candle: Candle) -> bool:
    if direction == "achat" and order_type == "limite":
        return candle.low <= entry
    if direction == "achat" and order_type == "stop":
        return candle.high >= entry
    if direction == "vente" and order_type == "limite":
        return candle.high >= entry
    if direction == "vente" and order_type == "stop":
        return candle.low <= entry
    return False


def _exit(direction: str, stop_loss: float, take_profit: float, candle: Candle) -> str | None:
    """Retourne tp, sl, ou None. Les deux dans la même bougie → sl."""
    if direction == "achat":
        hit_sl = candle.low <= stop_loss
        hit_tp = candle.high >= take_profit
    else:
        hit_sl = candle.high >= stop_loss
        hit_tp = candle.low <= take_profit
    if hit_sl:
        return "sl"
    if hit_tp:
        return "tp"
    return None


def summarize(rows: list[dict]) -> dict:
    """Taux et R moyen par score, puis par unité de temps.

    Dénominateur : plans terminés (TP, SL, expiré), hors démo et hors « en cours ».
    Taux = TP / terminés. R moyen = moyenne de (+R, −1, 0).
    """
    return {
        "by_score": {score: _bucket([r for r in rows if r.get("score") == score]) for score in ("A", "B", "C")},
        "by_timeframe": {
            tf: _bucket([r for r in rows if r.get("timeframe") == tf])
            for tf in _ordered_timeframes(rows)
        },
        "all": _bucket(rows),
    }


def _ordered_timeframes(rows: list[dict]) -> list[str]:
    order = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"]
    present = {r.get("timeframe") for r in rows}
    return [tf for tf in order if tf in present]


def _bucket(rows: list[dict]) -> dict:
    counts = {key: 0 for key in ("tp", "sl", "expire", "en_cours", "non_suivi")}
    r_values: list[float] = []
    for row in rows:
        code = row.get("outcome") or "en_cours"
        if row.get("is_demo"):
            code = "non_suivi"
        if code not in counts:
            code = "en_cours"
        counts[code] += 1
        if code in {"tp", "sl", "expire"} and row.get("r_result") is not None and not row.get("is_demo"):
            r_values.append(float(row["r_result"]))
    decided = counts["tp"] + counts["sl"] + counts["expire"]
    return {
        "plans": len(rows),
        "tp": counts["tp"],
        "sl": counts["sl"],
        "expire": counts["expire"],
        "en_cours": counts["en_cours"],
        "non_suivi": counts["non_suivi"],
        "decided": decided,
        "win_rate": None if decided == 0 else counts["tp"] / decided,
        "avg_r": None if not r_values else sum(r_values) / len(r_values),
    }
