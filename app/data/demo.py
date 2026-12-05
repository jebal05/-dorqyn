"""Bougies enregistrées, clairement marquées DONNÉES DE DÉMO."""

from __future__ import annotations

from datetime import datetime, timezone

from app.engine.indicators import Candle
from app.engine.tapes import demo_series
from app.engine.timeframes import TF_MINUTES


class DemoFeed:
    name = "demo"
    label = "DONNÉES DE DÉMO"
    is_demo = True

    def __init__(self) -> None:
        self._now: datetime | None = None
        self._cache: dict[str, list[Candle]] = {}

    def candles(self, symbol: str, timeframe: str, limit: int = 300) -> list[Candle]:
        if timeframe not in TF_MINUTES:
            raise ValueError(f"unité inconnue: {timeframe}")
        now = datetime.now(timezone.utc)
        if self._now is None or (now - self._now).total_seconds() > 30:
            self._now = now
            self._cache.clear()
        if timeframe not in self._cache:
            self._cache[timeframe] = demo_series(timeframe, self._now)
        series = self._cache[timeframe]
        if limit <= 0:
            return list(series)
        return list(series[-limit:])
