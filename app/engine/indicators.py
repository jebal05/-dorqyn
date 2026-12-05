"""RSI de Wilder, EMA, ATR, swings. Pas d'EMA100."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Candle:
    time: datetime
    open: float
    high: float
    low: float
    close: float

    def __post_init__(self) -> None:
        if self.high < self.low:
            raise ValueError("high < low")


def rsi(closes: list[float], period: int = 14) -> list[float | None]:
    """RSI de Wilder. La première valeur est à l'index `period`."""
    n = len(closes)
    out: list[float | None] = [None] * n
    if period < 1 or n <= period:
        return out

    gain_sum = 0.0
    loss_sum = 0.0
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        gain_sum += max(delta, 0.0)
        loss_sum += max(-delta, 0.0)
    avg_gain = gain_sum / period
    avg_loss = loss_sum / period
    out[period] = _rsi_value(avg_gain, avg_loss)
    for i in range(period + 1, n):
        delta = closes[i] - closes[i - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = _rsi_value(avg_gain, avg_loss)
    return out


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def ema(values: list[float], period: int) -> list[float | None]:
    """EMA. La graine est la moyenne des `period` premières valeurs."""
    n = len(values)
    out: list[float | None] = [None] * n
    if period < 1 or n < period:
        return out
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    k = 2.0 / (period + 1)
    prev = seed
    for i in range(period, n):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def atr(candles: list[Candle], period: int = 14) -> list[float | None]:
    """ATR de Wilder. La première valeur est à l'index `period`."""
    n = len(candles)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    trs: list[float] = []
    for i in range(1, n):
        prev_close = candles[i - 1].close
        c = candles[i]
        tr = max(c.high - c.low, abs(c.high - prev_close), abs(c.low - prev_close))
        trs.append(tr)
    if len(trs) < period:
        return out
    avg = sum(trs[:period]) / period
    out[period] = avg
    for i in range(period, len(trs)):
        avg = (avg * (period - 1) + trs[i]) / period
        out[i + 1] = avg
    return out


def last_defined(values: list[float | None]) -> float | None:
    for value in reversed(values):
        if value is not None:
            return value
    return None


@dataclass(frozen=True)
class Swing:
    index: int
    kind: str  # "high" ou "low"
    price: float


def swings(candles: list[Candle], k: int = 2) -> list[Swing]:
    """Pivot : le plus haut / plus bas des k bougies de chaque côté."""
    found: list[Swing] = []
    n = len(candles)
    if k < 1 or n < 2 * k + 1:
        return found
    for i in range(k, n - k):
        high = candles[i].high
        low = candles[i].low
        left = candles[i - k : i]
        right = candles[i + 1 : i + k + 1]
        if high > max(c.high for c in left) and high >= max(c.high for c in right):
            found.append(Swing(i, "high", high))
        if low < min(c.low for c in left) and low <= min(c.low for c in right):
            found.append(Swing(i, "low", low))
    return found
