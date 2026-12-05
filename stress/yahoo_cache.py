"""Flux Yahoo multi-symboles, avec cache et un seul appel par (symbole, intervalle) dans le TTL."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import httpx

from app.data.base import FeedError
from app.data.yahoo import parse_yahoo_chart, resample_candles
from app.engine.indicators import Candle

log = logging.getLogger("dorqyn.stress.yahoo")

_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
# intervalle API, plage, resampling éventuel
_QUERY: dict[str, tuple[str, str, str | None]] = {
    "M1": ("1m", "7d", None),
    "M5": ("5m", "60d", None),
    "M15": ("15m", "60d", None),
    "M30": ("30m", "60d", None),
    "H1": ("60m", "6mo", None),
    "H4": ("60m", "6mo", "H4"),
    "D1": ("1d", "5y", None),
    "W1": ("1wk", "10y", None),
}

# Partage le 60m entre H1 et H4.
_INTERVAL_TTL_KEY = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "60m": "60m", "1d": "1d", "1wk": "1wk"}


class CachedYahoo:
    name = "yahoo"
    is_demo = False

    def __init__(self, min_gap_sec: float = 0.6, ttl: dict[str, int] | None = None) -> None:
        self.min_gap_sec = min_gap_sec
        self.ttl = ttl or {}
        self._raw: dict[tuple[str, str, str], tuple[float, list[Candle]]] = {}
        self._last_http = 0.0
        self._client = httpx.Client(timeout=15.0, headers={"User-Agent": "Mozilla/5.0 (compatible; DorqynStress/0.1)"})

    def candles(self, yahoo_symbol: str, timeframe: str, limit: int = 400) -> list[Candle]:
        if timeframe not in _QUERY:
            raise FeedError(f"unité Yahoo inconnue: {timeframe}")
        interval, range_, resample = _QUERY[timeframe]
        raw = self._get_raw(yahoo_symbol, interval, range_)
        candles = resample_candles(raw, resample) if resample else raw
        if len(candles) < 20:
            raise FeedError(f"Yahoo {yahoo_symbol} {timeframe}: pas assez de bougies ({len(candles)})")
        if limit > 0:
            candles = candles[-limit:]
        return candles

    def _get_raw(self, symbol: str, interval: str, range_: str) -> list[Candle]:
        key = (symbol, interval, range_)
        now = time.time()
        ttl = self.ttl.get(interval, 60)
        hit = self._raw.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        wait = self.min_gap_sec - (now - self._last_http)
        if wait > 0:
            time.sleep(wait)
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                response = self._client.get(_URL.format(symbol=symbol), params={"interval": interval, "range": range_})
                self._last_http = time.time()
                if response.status_code == 429:
                    time.sleep(2.0 * (attempt + 1))
                    last_err = FeedError(f"Yahoo 429 sur {symbol} {interval}")
                    continue
                response.raise_for_status()
                candles = parse_yahoo_chart(response.json())
                self._raw[key] = (time.time(), candles)
                return candles
            except FeedError as exc:
                last_err = exc
                break
            except httpx.HTTPError as exc:
                last_err = FeedError(f"Yahoo {symbol} {interval}: {exc.__class__.__name__}")
                time.sleep(1.0 * (attempt + 1))
        raise last_err or FeedError(f"Yahoo {symbol} {interval} indisponible")

    def close(self) -> None:
        self._client.close()
