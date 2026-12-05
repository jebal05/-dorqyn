"""Pas de cotation et plancher d'ATR, par symbole. Défaut : or (2 décimales, 0,01)."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

# (décimales d'affichage, pas). L'or reste à 0,01, comme le moteur actuel.
_SPEC: dict[str, tuple[int, float]] = {
    "EURUSD": (5, 0.00001),
    "GBPUSD": (5, 0.00001),
    "AUDUSD": (5, 0.00001),
    "USDCHF": (5, 0.00001),
    "USDCAD": (5, 0.00001),
    "USDJPY": (3, 0.001),
    "XAUUSD": (2, 0.01),
    "XAGUSD": (3, 0.005),
    "WTI": (2, 0.01),
    "NAS100": (2, 0.25),
    "SPX500": (2, 0.25),
    "GER40": (2, 0.01),
    "CAC40": (2, 0.01),
    "BTCUSD": (2, 0.01),
}
_DEFAULT = (2, 0.01)
# Plancher d'ATR : 0,015 % du prix, au moins 2 pas — plus le 0,30 pensé pour l'or.
ATR_FRACTION = 0.00015


def price_digits(market: str = "XAUUSD") -> int:
    return _SPEC.get(market, _DEFAULT)[0]


def tick_size(market: str = "XAUUSD") -> float:
    return _SPEC.get(market, _DEFAULT)[1]


def round_price(price: float, market: str = "XAUUSD") -> float:
    tick = Decimal(str(tick_size(market)))
    steps = (Decimal(str(price)) / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return float(steps * tick)


def atr_floor(price: float, market: str = "XAUUSD") -> float:
    return max(abs(price) * ATR_FRACTION, tick_size(market) * 2)
