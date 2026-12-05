"""Lot et objectif. Le compte est en EUR, le cours de l'or est en USD."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from app.engine.ticks import atr_floor, round_price, tick_size


# 1,00 lot XAUUSD = 100 onces. 1 $ de mouvement = 100 $ par lot.
GOLD_CONTRACT_OZ = 100.0
LOT_STEP = 0.01
LOT_MIN = 0.01


@dataclass(frozen=True)
class LotQuote:
    lot: float
    risk_eur: float
    requested_eur: float
    raised_to_minimum: bool

    @property
    def warning(self) -> str | None:
        if not self.raised_to_minimum:
            return None
        return (
            "Lot minimum 0,01 : le risque réel du lot dépasse le risque demandé."
        )


def compute_lot(
    risk_eur: float,
    sl_distance: float,
    eurusd: float,
    contract: float = GOLD_CONTRACT_OZ,
    step: float = LOT_STEP,
) -> LotQuote:
    """lot = risque_EUR × EURUSD / (distance_$ × taille_contrat).

    EURUSD est le nombre de dollars pour 1 euro (environ 1,087).
    Le résultat est arrondi au pas (0,01), avec un minimum de 0,01.
    """
    if risk_eur <= 0:
        raise ValueError("le risque doit être positif")
    if sl_distance <= 0:
        raise ValueError("la distance de stop doit être positive")
    if eurusd <= 0:
        raise ValueError("le taux EURUSD doit être positif")
    if contract <= 0 or step <= 0:
        raise ValueError("contrat ou pas invalide")

    raw = risk_eur * eurusd / (sl_distance * contract)
    units = (Decimal(str(raw)) / Decimal(str(step))).quantize(
        Decimal("1"),
        rounding=ROUND_HALF_UP,
    )
    lot = float(units * Decimal(str(step)))
    raised = False
    if lot < LOT_MIN:
        lot = LOT_MIN
        raised = True
    lot = round(lot, 2)
    actual = lot * sl_distance * contract / eurusd
    return LotQuote(
        lot=lot,
        risk_eur=round(actual, 2),
        requested_eur=round(risk_eur, 2),
        raised_to_minimum=raised,
    )


def stop_price(direction: str, entry: float, structure: float, atr_value: float, market: str = "XAUUSD") -> float:
    """Stop au-delà de la structure, avec une marge liée à l'ATR.

    Achat : le stop est sous le creux de structure.
    Vente : le stop est au-dessus du sommet de structure.
    La distance ne descend pas sous 0,6 ATR.
    """
    tick = tick_size(market)
    atr_value = max(float(atr_value), atr_floor(entry, market))
    buffer = max(0.15 * atr_value, tick * 10)
    min_dist = max(0.60 * atr_value, tick * 30)
    if direction == "achat":
        sl = min(structure - buffer, entry - min_dist)
        if sl >= entry:
            sl = entry - min_dist
        if structure < entry and sl > structure - buffer:
            sl = structure - buffer
    elif direction == "vente":
        sl = max(structure + buffer, entry + min_dist)
        if sl <= entry:
            sl = entry + min_dist
        if structure > entry and sl < structure + buffer:
            sl = structure + buffer
    else:
        raise ValueError(f"sens inconnu: {direction}")
    sl = round_price(sl, market)
    if direction == "achat" and sl >= entry:
        sl = round_price(entry - tick, market)
    if direction == "vente" and sl <= entry:
        sl = round_price(entry + tick, market)
    # Après l'arrondi, rester strictement au-delà de la structure
    # quand la structure est du bon côté du prix.
    if direction == "achat" and structure < entry and sl >= structure:
        sl = round_price(structure - max(buffer, tick), market)
    if direction == "vente" and structure > entry and sl <= structure:
        sl = round_price(structure + max(buffer, tick), market)
    return sl


def take_profit(direction: str, entry: float, stop: float, r_multiple: float, market: str = "XAUUSD") -> float:
    """Objectif = entrée ± R × |entrée − stop|."""
    dist = abs(entry - stop)
    if direction == "achat":
        return round_price(entry + r_multiple * dist, market)
    if direction == "vente":
        return round_price(entry - r_multiple * dist, market)
    raise ValueError(f"sens inconnu: {direction}")
