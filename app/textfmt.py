"""Mise en forme française des nombres et des heures."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

_PARIS = ZoneInfo("Europe/Paris")
_MONTHS = (
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
)


def fr_price(value: float) -> str:
    """3824.1 → « 3 824,10 »."""
    sign = "-" if value < 0 else ""
    raw = f"{abs(value):,.2f}"
    return sign + raw.replace(",", " ").replace(".", ",")


def fr_r(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value))}R"
    return fr_price(value) + "R"


def paris_stamp(moment: datetime) -> str:
    local = moment.astimezone(_PARIS)
    return f"{local.day} {_MONTHS[local.month - 1]} {local.year}, {local:%H:%M:%S}"
