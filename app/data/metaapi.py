"""Bougies MetaApi. Lecture seule du flux historique.

Le jeton vient de METAAPI_TOKEN, ou d'un fichier (METAAPI_TOKEN_FILE,
sinon secrets/metaapi_token). Il n'est ni codé en dur ni journalisé.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.data.base import FeedError
from app.engine.indicators import Candle

_TF = {
    "M1": "1m",
    "M5": "5m",
    "M15": "15m",
    "M30": "30m",
    "H1": "1h",
    "H4": "4h",
    "D1": "1d",
    "W1": "1w",
}

_ROOT = Path(__file__).resolve().parents[2]


def load_token() -> str | None:
    env = os.environ.get("METAAPI_TOKEN", "").strip()
    if env:
        return env
    file_env = os.environ.get("METAAPI_TOKEN_FILE", "").strip()
    path = Path(file_env) if file_env else _ROOT / "secrets" / "metaapi_token"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip() or None
    return None


class MetaApiFeed:
    name = "metaapi"
    label = "MetaApi"
    is_demo = False

    def __init__(
        self,
        token: str,
        account_id: str,
        region: str = "london",
        broker_symbol: str = "XAUUSD",
    ) -> None:
        if not re.fullmatch(r"[A-Za-z0-9-]{2,64}", region):
            raise FeedError("région MetaApi invalide")
        if not re.fullmatch(r"[A-Za-z0-9-]{4,80}", account_id):
            raise FeedError("identifiant de compte MetaApi invalide")
        self.token = token
        self.account_id = account_id
        self.region = region
        self.broker_symbol = broker_symbol
        self._base = f"https://mt-market-data-client-api-v1.{region}.agiliumtrade.ai"

    def candles(self, symbol: str, timeframe: str, limit: int = 300) -> list[Candle]:
        if timeframe not in _TF:
            raise FeedError(f"unité MetaApi inconnue: {timeframe}")
        url = (
            f"{self._base}/users/current/accounts/{self.account_id}"
            f"/historical-market-data/symbols/{self.broker_symbol}"
            f"/timeframes/{_TF[timeframe]}/candles"
        )
        # auth-token n'est pas recopié dans les erreurs.
        headers = {"auth-token": self.token, "Accept": "application/json"}
        try:
            response = httpx.get(url, headers=headers, params={"limit": limit}, timeout=12.0)
        except httpx.HTTPError as exc:
            raise FeedError(f"MetaApi injoignable ({exc.__class__.__name__})") from exc
        if response.status_code >= 400:
            raise FeedError(f"MetaApi HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise FeedError("MetaApi a renvoyé une réponse illisible") from exc
        candles = parse_metaapi_candles(payload)
        if len(candles) < 20:
            raise FeedError("MetaApi n'a pas renvoyé assez de bougies")
        if limit > 0:
            candles = candles[-limit:]
        return candles


def parse_metaapi_candles(payload: object) -> list[Candle]:
    if isinstance(payload, dict):
        rows = payload.get("candles") or payload.get("data") or []
    elif isinstance(payload, list):
        rows = payload
    else:
        raise FeedError("format MetaApi inattendu")
    candles: list[Candle] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_time = row.get("time") or row.get("brokerTime") or row.get("startTime")
        if not raw_time or None in (row.get("open"), row.get("high"), row.get("low"), row.get("close")):
            continue
        when = _parse_time(str(raw_time))
        o = float(row["open"])
        h = float(row["high"])
        l = float(row["low"])
        c = float(row["close"])
        candles.append(Candle(when, o, max(h, o, c), min(l, o, c), c))
    candles.sort(key=lambda item: item.time)
    return candles


def _parse_time(raw: str) -> datetime:
    text = raw.replace("Z", "+00:00")
    if " " in text and "T" not in text:
        text = text.replace(" ", "T")
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc)
