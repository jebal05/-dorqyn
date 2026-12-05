"""Issue d'un plan + excursion max en R (2R / 3R avant le SL). Aucun ordre."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.engine.indicators import Candle
from app.engine.outcomes import _entry_touched


@dataclass(frozen=True)
class ROutcome:
    code: str  # tp, sl, expire, en_cours  (tp = objectif du plan, souvent 2R)
    r_result: float | None
    note: str
    max_r: float | None
    hit_2r: bool
    hit_3r: bool
    first_touch: str  # sl, 2r, none
    filled: bool
    r_if_tp2: float | None
    r_if_tp3: float | None


def _fav_r(direction: str, entry: float, dist: float, candle: Candle) -> float:
    if dist <= 0:
        return 0.0
    if direction == "achat":
        return (candle.high - entry) / dist
    return (entry - candle.low) / dist


def _hit_sl(direction: str, stop_loss: float, candle: Candle) -> bool:
    if direction == "achat":
        return candle.low <= stop_loss
    return candle.high >= stop_loss


def _hit_level(direction: str, level: float, candle: Candle) -> bool:
    if direction == "achat":
        return candle.high >= level
    return candle.low <= level


def resolve_r(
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
) -> ROutcome:
    """Parcourt les bougies après l'ouverture. SL et 2R dans la même bougie → SL en premier."""
    dist = abs(entry - stop_loss)
    level_2r = entry + 2.0 * dist if direction == "achat" else entry - 2.0 * dist
    level_3r = entry + 3.0 * dist if direction == "achat" else entry - 3.0 * dist
    future = [c for c in candles if c.time >= opened_at]
    filled = order_type == "marché"
    max_r = 0.0 if filled else None
    hit_2r = False
    hit_3r = False
    first_touch = "none"
    official: str | None = None

    for candle in future:
        if candle.time >= follow_until:
            break
        if not filled:
            if not _entry_touched(direction, order_type, entry, candle):
                continue
            filled = True
            max_r = 0.0
        sl_now = _hit_sl(direction, stop_loss, candle)
        if sl_now:
            # Même bougie que 2R/3R : on compte le SL, pas les objectifs.
            if official is None:
                official = "sl"
            if first_touch == "none":
                first_touch = "sl"
            break
        fav = _fav_r(direction, entry, dist, candle)
        max_r = fav if max_r is None else max(max_r, fav)
        if not hit_2r and (max_r >= 2.0 - 1e-12 or _hit_level(direction, level_2r, candle)):
            hit_2r = True
            if first_touch == "none":
                first_touch = "2r"
        if not hit_3r and (max_r >= 3.0 - 1e-12 or _hit_level(direction, level_3r, candle)):
            hit_3r = True
        if official is None and _hit_level(direction, take_profit, candle):
            official = "tp"

    def closed_r(hit: bool) -> float | None:
        if official == "sl" and not hit:
            return -1.0
        if hit:
            return 2.0 if hit is hit_2r and hit == hit_2r else None
        return None

    # r_if_tp2 / r_if_tp3 seulement une fois le suivi terminé (ou SL/TP déjà connus).
    ended = official in {"tp", "sl"} or now >= follow_until
    if not filled and now >= follow_until:
        official = official or "expire"
        note = "Niveau d'entrée non touché avant la fin du suivi."
        return ROutcome("expire", 0.0, note, None, False, False, "none", False, 0.0, 0.0)
    if not filled:
        return ROutcome("en_cours", None, "En attente du niveau d'entrée.", None, False, False, "none", False, None, None)

    if official is None:
        if now >= follow_until:
            official = "expire"
        else:
            official = "en_cours"

    if official == "tp":
        r_result = round(float(r_multiple), 4)
        note = "Objectif du plan touché avant le stop."
    elif official == "sl":
        r_result = -1.0
        note = "Stop touché avant l'objectif du plan."
    elif official == "expire":
        r_result = 0.0
        note = "Ni l'objectif du plan ni le stop touchés pendant le suivi."
    else:
        r_result = None
        note = "Niveau touché, objectif et stop pas encore atteints."

    r_tp2 = r_tp3 = None
    if ended:
        r_tp2 = 2.0 if hit_2r else (-1.0 if official == "sl" else 0.0)
        r_tp3 = 3.0 if hit_3r else (-1.0 if official == "sl" else 0.0)

    return ROutcome(
        code=official,
        r_result=r_result,
        note=note,
        max_r=None if max_r is None else round(float(max_r), 4),
        hit_2r=hit_2r,
        hit_3r=hit_3r,
        first_touch=first_touch,
        filled=True,
        r_if_tp2=r_tp2,
        r_if_tp3=r_tp3,
    )
