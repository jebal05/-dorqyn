"""Choisit un seul flux pour toute l'analyse (pas de mélange démo / réel)."""

from __future__ import annotations

import logging
import os

from app.data.base import FeedError, PriceFeed
from app.data.demo import DemoFeed
from app.data.metaapi import MetaApiFeed, load_token
from app.data.yahoo import YahooFeed

log = logging.getLogger("filon.feed")


def metaapi_configured() -> bool:
    account = os.environ.get("METAAPI_ACCOUNT_ID", "").strip()
    return bool(account and load_token())


def build_metaapi() -> MetaApiFeed:
    token = load_token()
    account = os.environ.get("METAAPI_ACCOUNT_ID", "").strip()
    if not token or not account:
        raise FeedError("MetaApi n'est pas configuré")
    region = os.environ.get("METAAPI_REGION", "london").strip() or "london"
    symbol = os.environ.get("METAAPI_SYMBOL", "XAUUSD").strip() or "XAUUSD"
    return MetaApiFeed(token, account, region, symbol)


def candidate_feeds(source: str | None = None) -> list[PriceFeed]:
    """Ordre d'essai. `auto` : MetaApi si le jeton est là, puis Yahoo, puis démo."""
    mode = (source or os.environ.get("DATA_SOURCE") or "auto").strip().lower()
    if mode == "demo":
        return [DemoFeed()]
    if mode == "yahoo":
        return [YahooFeed()]
    if mode == "metaapi":
        return [build_metaapi()]
    if mode != "auto":
        raise FeedError(f"DATA_SOURCE inconnu: {mode}")
    feeds: list[PriceFeed] = []
    if metaapi_configured():
        try:
            feeds.append(build_metaapi())
        except FeedError as exc:
            log.warning("MetaApi ignoré: %s", exc)
    feeds.append(YahooFeed())
    feeds.append(DemoFeed())
    return feeds


def probe(feed: PriceFeed) -> None:
    """Vérifie qu'un flux répond, sans écrire le jeton."""
    candles = feed.candles("XAUUSD", "H1", 40)
    if len(candles) < 20:
        raise FeedError(f"{feed.name} trop court")
