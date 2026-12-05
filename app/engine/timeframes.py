"""Unités de temps acceptées et unité supérieure pour l'EMA50."""

from __future__ import annotations

from datetime import timedelta

# Minutes par bougie. W1 sert seulement de contexte pour le D1.
TF_MINUTES: dict[str, int] = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "M30": 30,
    "H1": 60,
    "H4": 240,
    "D1": 1440,
    "W1": 10080,
}

# Ce que l'utilisateur peut demander dans le chat.
USER_TIMEFRAMES: tuple[str, ...] = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")

# Tendance : EMA50 de l'unité immédiatement supérieure.
HIGHER_TIMEFRAME: dict[str, str] = {
    "M1": "M5",
    "M5": "M15",
    "M15": "M30",
    "M30": "H1",
    "H1": "H4",
    "H4": "D1",
    "D1": "W1",
}

DEFAULT_TIMEFRAME = "H1"
EXPIRY_BARS = 8


def timeframe_delta(timeframe: str) -> timedelta:
    if timeframe not in TF_MINUTES:
        raise ValueError(f"unité inconnue: {timeframe}")
    return timedelta(minutes=TF_MINUTES[timeframe])


def higher_timeframe(timeframe: str) -> str:
    try:
        return HIGHER_TIMEFRAME[timeframe]
    except KeyError as exc:
        raise ValueError(f"unité inconnue: {timeframe}") from exc
