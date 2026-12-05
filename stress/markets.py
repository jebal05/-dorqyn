"""Marchés du test de charge et horaires (Europe/Paris). Analyse seulement."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
# L'or et les autres marchés hors BTC ne sont ajoutés qu'à partir de ce moment.
MAJORS_FROM = datetime(2026, 12, 7, 0, 0, tzinfo=PARIS)


@dataclass(frozen=True)
class StressMarket:
    symbol: str
    yahoo: str
    name: str
    contract: float
    session: str  # always, cme, cash_eu, fx
    digits: int
    start_from: datetime | None  # None = dès maintenant


# Fréquence des plans (minutes). H1+ moins souvent pour limiter Yahoo.
PLAN_EVERY_MIN = {"M1": 1, "M5": 1, "M15": 1, "H1": 5, "H4": 15, "D1": 60}
PLAN_TIMEFRAMES = ("M1", "M5", "M15", "H1", "H4", "D1")

# Durée de cache des requêtes Yahoo (secondes), par intervalle API.
FETCH_TTL_SEC = {"1m": 60, "5m": 120, "15m": 180, "30m": 300, "60m": 600, "1d": 1800, "1wk": 3600}

MARKETS: tuple[StressMarket, ...] = (
    StressMarket("BTCUSD", "BTC-USD", "Bitcoin", 1.0, "always", 2, None),
    StressMarket("XAUUSD", "GC=F", "Or COMEX", 100.0, "cme", 2, MAJORS_FROM),
    StressMarket("XAGUSD", "SI=F", "Argent COMEX", 5000.0, "cme", 3, MAJORS_FROM),
    StressMarket("WTI", "CL=F", "Pétrole WTI", 100.0, "cme", 2, MAJORS_FROM),
    StressMarket("NAS100", "NQ=F", "Nasdaq NQ", 1.0, "cme", 2, MAJORS_FROM),
    StressMarket("SPX500", "ES=F", "S&P ES", 1.0, "cme", 2, MAJORS_FROM),
    StressMarket("GER40", "^GDAXI", "DAX", 1.0, "cash_eu", 2, MAJORS_FROM),
    StressMarket("CAC40", "^FCHI", "CAC 40", 1.0, "cash_eu", 2, MAJORS_FROM),
    StressMarket("EURUSD", "EURUSD=X", "EURUSD", 100_000.0, "fx", 5, MAJORS_FROM),
    StressMarket("GBPUSD", "GBPUSD=X", "GBPUSD", 100_000.0, "fx", 5, MAJORS_FROM),
    StressMarket("USDJPY", "USDJPY=X", "USDJPY", 100_000.0, "fx", 3, MAJORS_FROM),
)


def market_by_symbol(symbol: str) -> StressMarket:
    for m in MARKETS:
        if m.symbol == symbol:
            return m
    raise KeyError(symbol)


def is_session_open(market: StressMarket, now: datetime | None = None) -> bool:
    now = (now or datetime.now(PARIS)).astimezone(PARIS)
    if market.start_from and now < market.start_from:
        return False
    wd = now.weekday()  # 0=lun
    t = now.time()
    if market.session == "always":
        return True
    if market.session == "cme":
        # Dimanche 18:00 ET = lundi 00:00 Paris, jusqu'au vendredi 17:00 ET = 23:00 Paris.
        # Pause quotidienne 17:00–18:00 ET = 23:00–00:00 Paris (lun–jeu).
        if wd == 5:
            return False
        if wd == 6:
            return False
        if wd == 4:
            return t < time(23, 0)
        return t < time(23, 0) or t >= time(0, 0) and not (time(23, 0) <= t)
    if market.session == "cash_eu":
        if wd >= 5:
            return False
        return time(9, 0) <= t < time(17, 30)
    if market.session == "fx":
        # Dim 23:00 Paris → ven 23:00 Paris.
        if wd == 5:
            return False
        if wd == 6:
            return t >= time(23, 0)
        if wd == 4:
            return t < time(23, 0)
        return True
    return False


def open_markets(now: datetime | None = None) -> list[StressMarket]:
    now = now or datetime.now(PARIS)
    return [m for m in MARKETS if is_session_open(m, now)]


def due_timeframes(last_plan_at: dict[tuple[str, str], datetime], symbol: str, now: datetime) -> list[str]:
    due = []
    for tf, every in PLAN_EVERY_MIN.items():
        key = (symbol, tf)
        prev = last_plan_at.get(key)
        if prev is None or (now - prev) >= timedelta(minutes=every - 0.05):
            due.append(tf)
    return due
