"""Bougies enregistrées pour la démo et les tests.

Les prix sont fabriqués. Ils ne sont pas un historique de marché.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.engine.indicators import Candle
from app.engine.timeframes import TF_MINUTES

# Dernier cours du setup complet. Le contexte de tendance finit au même niveau.
FINAL_PRICE = 3824.0

# Géométrie par défaut du W (en dollars).
PEAK = 3820.0
LOW1 = 3804.0
NECK = 3816.0
SWEEP_LOW = 3800.0
SWEEP_CLOSE = 3812.0


def _segment(start: float, end: float, n: int) -> list[float]:
    if n < 2:
        raise ValueError("segment trop court")
    return [start + (end - start) * i / (n - 1) for i in range(n)]


def _glue(parts: list[list[float]]) -> list[float]:
    out: list[float] = []
    for part in parts:
        if out and abs(part[0] - out[-1]) < 1e-9:
            out.extend(part[1:])
        else:
            out.extend(part)
    return out


def _end_open(timeframe: str, now: datetime) -> datetime:
    minutes = TF_MINUTES[timeframe]
    size = minutes * 60
    epoch = int(now.timestamp())
    floored = epoch - (epoch % size)
    # Dernière bougie déjà clôturée.
    return datetime.fromtimestamp(floored, tz=timezone.utc) - timedelta(minutes=minutes)


def _stamp(timeframe: str, n: int, now: datetime) -> list[datetime]:
    delta = timedelta(minutes=TF_MINUTES[timeframe])
    last = _end_open(timeframe, now)
    first = last - delta * (n - 1)
    return [first + delta * i for i in range(n)]


def _from_closes(
    timeframe: str,
    closes: list[float],
    now: datetime,
    *,
    wick: float = 0.35,
    overrides: dict[int, dict[str, float]] | None = None,
) -> list[Candle]:
    overrides = overrides or {}
    times = _stamp(timeframe, len(closes), now)
    candles: list[Candle] = []
    prev = closes[0]
    for i, close in enumerate(closes):
        open_ = prev if i else close
        high = max(open_, close) + wick
        low = min(open_, close) - wick
        if i in overrides:
            high = overrides[i].get("high", high)
            low = overrides[i].get("low", low)
            open_ = overrides[i].get("open", open_)
            close = overrides[i].get("close", close)
        high = max(high, open_, close)
        low = min(low, open_, close)
        candles.append(Candle(times[i], open_, high, low, close))
        prev = close
    return candles


def pattern_signal(
    timeframe: str,
    *,
    confirm: bool = True,
    now: datetime | None = None,
    peak: float = PEAK,
    low1: float = LOW1,
    neck: float = NECK,
    sweep_low: float = SWEEP_LOW,
    final: float = FINAL_PRICE,
) -> list[Candle]:
    """W + sweep. `confirm=True` clôture au-delà du milieu (setup complet).

    `confirm=False` laisse le cours sous le milieu : confluence partielle.
    """
    now = now or datetime.now(timezone.utc)
    rise = _segment(peak - 52.0, peak, 30)
    drop = _segment(peak, low1, 8)
    bounce = _segment(low1, neck, 7)
    ease = _segment(neck, SWEEP_CLOSE - 1.0, 6)
    pre = _glue([rise, drop, bounce, ease])
    sweep_index = len(pre)
    closes = pre + [SWEEP_CLOSE]
    if confirm:
        tail = _segment(SWEEP_CLOSE, final, 6)
        closes = _glue([closes, tail])
    else:
        # Sous le milieu : le sommet central reste au-dessus du dernier cours.
        under = min(neck - 1.8, SWEEP_CLOSE + 1.2)
        closes = closes + [SWEEP_CLOSE + 0.4, SWEEP_CLOSE + 0.8, under, under - 0.2]
    # Le creux du sweep doit passer sous le creux du premier bas.
    low1_low = low1 - 0.4
    overrides = {
        sweep_index: {
            "low": sweep_low,
            "close": SWEEP_CLOSE,
            "open": SWEEP_CLOSE - 1.0,
        }
    }
    candles = _from_closes(timeframe, closes, now, wick=0.4, overrides=overrides)
    # Le premier bas doit rester au-dessus de la mèche de sweep, sinon le
    # sweep ne « prend » pas un creux antérieur.
    if not (sweep_low < low1_low):
        raise RuntimeError("le sweep doit passer sous le premier creux")
    return candles


def trend_context(
    timeframe: str,
    end_price: float = FINAL_PRICE,
    *,
    now: datetime | None = None,
    bars: int = 120,
    drop: float = 180.0,
) -> list[Candle]:
    """Hausse régulière : l'EMA50 finit sous le dernier cours."""
    now = now or datetime.now(timezone.utc)
    closes = _segment(end_price - drop, end_price, bars)
    return _from_closes(timeframe, closes, now, wick=0.6)


def drift_signal(
    timeframe: str,
    end_price: float = FINAL_PRICE,
    *,
    now: datetime | None = None,
    bars: int = 90,
) -> list[Candle]:
    """Hausse stricte, sans swing : pas de sweep, pas de W, pas de divergence."""
    now = now or datetime.now(timezone.utc)
    closes = _segment(end_price - 40.0, end_price, bars)
    return _from_closes(timeframe, closes, now, wick=0.25)


def demo_series(timeframe: str, now: datetime | None = None) -> list[Candle]:
    """Série de démo par unité.

    H1 : setup complet (score A).
    M5 : même structure sans clôture au-delà du milieu (score B).
    Les autres unités : dérive ou tendance, pour un plan plus faible.
    """
    now = now or datetime.now(timezone.utc)
    if timeframe == "H1":
        return pattern_signal("H1", confirm=True, now=now)
    if timeframe == "M5":
        return pattern_signal("M5", confirm=False, now=now)
    if timeframe in {"H4", "D1", "W1", "M30"}:
        return trend_context(timeframe, FINAL_PRICE, now=now, bars=120)
    return drift_signal(timeframe, FINAL_PRICE, now=now)

