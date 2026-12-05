"""Repli gratuit : future or COMEX (GC=F), pas le spot XAUUSD.

Yahoo ne publie plus de série XAUUSD=X. GC=F donne des bougies d'or
fiables (M1 à W1). Le libellé le dit explicitement.
YAHOO_SYMBOL permet de pointer un autre symbole si besoin.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

from app.data.base import FeedError
from app.engine.indicators import Candle
from app.engine.timeframes import TF_MINUTES

# (intervalle Yahoo, plage). H4 est reconstruit depuis le H1.
_QUERY: dict[str, tuple[str, str, str | None]] = {
    "M1": ("1m", "7d", None),
    "M5": ("5m", "60d", None),
    "M15": ("15m", "60d", None),
    "M30": ("30m", "60d", None),
    "H1": ("60m", "60d", None),
    "H4": ("60m", "6mo", "H4"),
    "D1": ("1d", "5y", None),
    "W1": ("1wk", "10y", None),
}

_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"


class YahooFeed:
    name = "yahoo"
    is_demo = False

    def __init__(self, symbol: str | None = None) -> None:
        self.symbol = (symbol or os.environ.get("YAHOO_SYMBOL") or "GC=F").strip()
        if self.symbol == "GC=F":
            self.label = "Future COMEX GC=F — proxy, pas le spot XAUUSD"
        else:
            self.label = f"Yahoo {self.symbol}"

    def candles(self, symbol: str, timeframe: str, limit: int = 300) -> list[Candle]:
        if timeframe not in _QUERY:
            raise FeedError(f"unité Yahoo inconnue: {timeframe}")
        interval, range_, resample = _QUERY[timeframe]
        params = {"interval": interval, "range": range_}
        headers = {"User-Agent": "Mozilla/5.0 (compatible; Dorqyn/0.1)"}
        try:
            response = httpx.get(
                _URL.format(symbol=self.symbol),
                params=params,
                headers=headers,
                timeout=12.0,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPError as exc:
            raise FeedError(f"Yahoo indisponible ({exc.__class__.__name__})") from exc
        candles = parse_yahoo_chart(payload)
        if resample:
            candles = resample_candles(candles, resample)
        if len(candles) < 20:
            raise FeedError("Yahoo n'a pas renvoyé assez de bougies")
        if limit > 0:
            candles = candles[-limit:]
        return candles


def parse_yahoo_chart(payload: dict) -> list[Candle]:
    chart = payload.get("chart") or {}
    result = chart.get("result")
    if not result:
        error = chart.get("error") or {}
        detail = error.get("description") or "réponse vide"
        raise FeedError(f"Yahoo: {detail}")
    block = result[0]
    timestamps = block.get("timestamp") or []
    quote = ((block.get("indicators") or {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    candles: list[Candle] = []
    for i, ts in enumerate(timestamps):
        try:
            o = opens[i]
            h = highs[i]
            l = lows[i]
            c = closes[i]
        except IndexError:
            continue
        if None in (o, h, l, c):
            continue
        high = max(float(h), float(o), float(c))
        low = min(float(l), float(o), float(c))
        candles.append(
            Candle(
                time=datetime.fromtimestamp(int(ts), tz=timezone.utc),
                open=float(o),
                high=high,
                low=low,
                close=float(c),
            )
        )
    candles.sort(key=lambda item: item.time)
    return candles


def resample_candles(candles: list[Candle], timeframe: str) -> list[Candle]:
    """Regroupe des bougies plus fines sur une borne UTC (utilisé pour le H4)."""
    if timeframe not in TF_MINUTES:
        raise FeedError(f"unité inconnue: {timeframe}")
    size = TF_MINUTES[timeframe] * 60
    buckets: dict[int, list[Candle]] = {}
    for candle in candles:
        epoch = int(candle.time.timestamp())
        key = epoch - (epoch % size)
        buckets.setdefault(key, []).append(candle)
    out: list[Candle] = []
    for key in sorted(buckets):
        group = buckets[key]
        out.append(
            Candle(
                time=datetime.fromtimestamp(key, tz=timezone.utc),
                open=group[0].open,
                high=max(item.high for item in group),
                low=min(item.low for item in group),
                close=group[-1].close,
            )
        )
    return out
