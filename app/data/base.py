"""Flux de prix. Lecture seule : aucun ordre n'est passé."""

from __future__ import annotations

from typing import Protocol

from app.engine.indicators import Candle


class FeedError(RuntimeError):
    pass


class PriceFeed(Protocol):
    name: str
    label: str
    is_demo: bool

    def candles(self, symbol: str, timeframe: str, limit: int = 300) -> list[Candle]:
        """Bougies de la plus ancienne à la plus récente."""
