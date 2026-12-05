"""Lecture d'un plan d'entrée.

Setup complet (score A), sur l'unité demandée :
sweep de liquidité + divergence RSI + figure W ou M dont la dernière
clôture passe le milieu (sommet central du W, creux central du M)
+ tendance dans le même sens (cours au-dessus / en dessous de l'EMA50
de l'unité supérieure). Entrée au marché.

Sinon un ordre en attente (limite ou stop) sur le niveau le plus parlant,
stop au-delà de la structure, objectif à R (2 par défaut). Score B si au
moins deux éléments convergent, score C sinon.

Le moteur ne refuse jamais un plan : il dit la qualité du signal.
Il n'envoie aucun ordre.

Non implémenté — ne pas inventer :
la détection « bulles d'apesanteur » (M5 + support / résistance). Le
fichier source n'est pas dans ce dépôt. Point d'extension : cette
fonction, si la règle est fournie plus tard.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from app.engine.indicators import Candle, Swing, atr, ema, last_defined, rsi, swings
from app.engine.risk import compute_lot, stop_price, take_profit
from app.engine.ticks import atr_floor, round_price, tick_size
from app.engine.timeframes import EXPIRY_BARS, higher_timeframe, timeframe_delta
from app.textfmt import fr_price, fr_r

RSI_PERIOD = 14
ATR_PERIOD = 14
TREND_EMA_PERIOD = 50  # jamais 100


@dataclass(frozen=True)
class Sweep:
    direction: str
    index: int
    level: float
    extreme: float


@dataclass(frozen=True)
class Divergence:
    direction: str
    index_a: int
    index_b: int
    price_a: float
    price_b: float
    rsi_a: float
    rsi_b: float


@dataclass(frozen=True)
class WMPattern:
    direction: str
    kind: str  # W ou M
    index_a: int
    index_b: int
    extreme_a: float
    extreme_b: float
    midpoint: float  # milieu : sommet central du W, creux central du M
    confirmed: bool


@dataclass
class TradePlan:
    market: str
    timeframe: str
    higher_timeframe: str
    score: str
    score_label: str
    direction: str
    order_type: str
    entry: float
    stop_loss: float
    take_profit: float
    r_multiple: float
    sl_distance: float
    lot: float
    risk_eur: float
    risk_eur_requested: float
    expiry: datetime | None
    reason: str
    trend: str
    ema50: float | None
    level_label: str
    confluences: list[str]
    missing: list[str]
    source_label: str
    is_demo: bool
    warnings: list[str]
    eurusd: float

    def to_dict(self) -> dict:
        return {
            "market": self.market,
            "timeframe": self.timeframe,
            "higher_timeframe": self.higher_timeframe,
            "score": self.score,
            "score_label": self.score_label,
            "direction": self.direction,
            "direction_label": "Achat" if self.direction == "achat" else "Vente",
            "order_type": self.order_type,
            "order_label": _order_label(self.order_type),
            "entry": self.entry,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "r_multiple": self.r_multiple,
            "sl_distance": self.sl_distance,
            "lot": self.lot,
            "risk_eur": self.risk_eur,
            "risk_eur_requested": self.risk_eur_requested,
            "expiry": self.expiry.isoformat() if self.expiry else None,
            "reason": self.reason,
            "trend": self.trend,
            "trend_label": {"achat": "Haussière", "vente": "Baissière"}.get(self.trend, "Neutre"),
            "ema50": None if self.ema50 is None else round(self.ema50, 2),
            "level_label": self.level_label,
            "confluences": list(self.confluences),
            "missing": list(self.missing),
            "source_label": self.source_label,
            "is_demo": self.is_demo,
            "warnings": list(self.warnings),
            "eurusd": self.eurusd,
        }


def closed_candles(candles: list[Candle], timeframe: str, now: datetime) -> list[Candle]:
    """Retire la bougie encore ouverte."""
    if not candles:
        return []
    delta = timeframe_delta(timeframe)
    if candles[-1].time + delta > now:
        return candles[:-1]
    return list(candles)


def find_sweep(candles: list[Candle], pivots: list[Swing], atr_value: float, market: str = "XAUUSD") -> Sweep | None:
    """Mèche au-delà d'un swing puis clôture de retour. La plus récente gagne."""
    if not candles:
        return None
    pierce = max(0.15 * atr_value, tick_size(market) * 5)
    last = len(candles) - 1
    window = max(0, last - 30)
    best: Sweep | None = None
    for pivot in pivots:
        if pivot.index < window - 15:
            continue
        for i in range(max(pivot.index + 1, window), last + 1):
            c = candles[i]
            if pivot.kind == "low" and c.low < pivot.price - pierce and c.close > pivot.price:
                chosen = Sweep("achat", i, pivot.price, c.low)
            elif pivot.kind == "high" and c.high > pivot.price + pierce and c.close < pivot.price:
                chosen = Sweep("vente", i, pivot.price, c.high)
            else:
                continue
            if best is None or chosen.index >= best.index:
                best = chosen
    return best


def find_divergence(
    pivots: list[Swing],
    rsi_values: list[float | None],
    direction: str,
) -> Divergence | None:
    """Deux derniers swings : creux plus bas / RSI plus haut, ou l'inverse."""
    kind = "low" if direction == "achat" else "high"
    points = [p for p in pivots if p.kind == kind]
    if len(points) < 2:
        return None
    a, b = points[-2], points[-1]
    if b.index - a.index < 3:
        return None
    if a.index >= len(rsi_values) or b.index >= len(rsi_values):
        return None
    rsi_a = rsi_values[a.index]
    rsi_b = rsi_values[b.index]
    if rsi_a is None or rsi_b is None:
        return None
    if direction == "achat" and b.price < a.price and rsi_b > rsi_a:
        return Divergence(direction, a.index, b.index, a.price, b.price, rsi_a, rsi_b)
    if direction == "vente" and b.price > a.price and rsi_b < rsi_a:
        return Divergence(direction, a.index, b.index, a.price, b.price, rsi_a, rsi_b)
    return None


def find_wm(
    candles: list[Candle],
    pivots: list[Swing],
    atr_value: float,
    direction: str,
) -> WMPattern | None:
    """W (deux creux) ou M (deux sommets) sur les deux derniers swings.

    Le milieu est le sommet entre les deux creux, ou le creux entre les
    deux sommets. Confirmé seulement si la dernière clôture le dépasse.
    """
    kind_pivot = "low" if direction == "achat" else "high"
    points = [p for p in pivots if p.kind == kind_pivot]
    if len(points) < 2 or len(candles) < 5:
        return None
    a, b = points[-2], points[-1]
    if b.index - a.index < 4 or b.index >= len(candles):
        return None
    between = candles[a.index + 1 : b.index]
    if len(between) < 2:
        return None
    if direction == "achat":
        midpoint = max(c.high for c in between)
        height = midpoint - min(a.price, b.price)
        if midpoint <= max(a.price, b.price):
            return None
        confirmed = candles[-1].close > midpoint
        kind = "W"
    else:
        midpoint = min(c.low for c in between)
        height = max(a.price, b.price) - midpoint
        if midpoint >= min(a.price, b.price):
            return None
        confirmed = candles[-1].close < midpoint
        kind = "M"
    if height < 0.8 * atr_value:
        return None
    tolerance = max(atr_value, 0.40 * height)
    if abs(a.price - b.price) > tolerance:
        return None
    return WMPattern(
        direction=direction,
        kind=kind,
        index_a=a.index,
        index_b=b.index,
        extreme_a=a.price,
        extreme_b=b.price,
        midpoint=midpoint,
        confirmed=confirmed,
    )


def trend_vs_ema(higher: list[Candle], price: float) -> tuple[str, float | None]:
    """Cours de l'unité demandée contre l'EMA50 de l'unité supérieure."""
    if len(higher) < TREND_EMA_PERIOD:
        return "neutre", None
    values = ema([c.close for c in higher], TREND_EMA_PERIOD)
    level = last_defined(values)
    if level is None:
        return "neutre", None
    band = max(0.05, abs(price) * 0.00008)
    if price > level + band:
        return "achat", level
    if price < level - band:
        return "vente", level
    return "neutre", level


def inspect_setup(
    signal: list[Candle],
    higher: list[Candle],
    *,
    timeframe: str,
    now: datetime | None = None,
) -> dict:
    """Détail brut, utile pour comprendre un score."""
    now = now or datetime.now(timezone.utc)
    htf = higher_timeframe(timeframe)
    candles = closed_candles(signal, timeframe, now)
    context = closed_candles(higher, htf, now)
    if len(candles) < 2:
        return {"error": "pas assez de bougies", "n": len(candles)}
    atr_value = last_defined(atr(candles, ATR_PERIOD)) or max(candles[-1].close * 0.0015, 0.3)
    pivots = swings(candles, 2)
    rsi_values = rsi([c.close for c in candles], RSI_PERIOD)
    return {
        "n": len(candles),
        "last": candles[-1].close,
        "atr": atr_value,
        "swings": [(p.kind, p.index, round(p.price, 2)) for p in pivots],
        "sweep": find_sweep(candles, pivots, atr_value),
        "div_achat": find_divergence(pivots, rsi_values, "achat"),
        "div_vente": find_divergence(pivots, rsi_values, "vente"),
        "w": find_wm(candles, pivots, atr_value, "achat"),
        "m": find_wm(candles, pivots, atr_value, "vente"),
        "trend": trend_vs_ema(context, candles[-1].close),
        "rsi_at_lows": [
            (p.index, round(p.price, 2), None if rsi_values[p.index] is None else round(rsi_values[p.index], 2))
            for p in pivots
            if p.kind == "low"
        ],
    }


def analyze(
    signal: list[Candle],
    higher: list[Candle],
    *,
    timeframe: str,
    risk_eur: float,
    r_multiple: float,
    eurusd: float,
    contract: float,
    now: datetime | None = None,
    source_label: str = "",
    is_demo: bool = False,
    market: str = "XAUUSD",
) -> TradePlan:
    """Toujours un plan : marché si le setup est complet, sinon ordre en attente."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    htf = higher_timeframe(timeframe)
    candles = closed_candles(signal, timeframe, now)
    context = closed_candles(higher, htf, now)
    if len(candles) < 2:
        candles = list(signal[-2:]) if len(signal) >= 2 else list(signal)
    if not candles:
        raise ValueError("aucune bougie")

    price = candles[-1].close
    atr_value = last_defined(atr(candles, ATR_PERIOD)) if len(candles) > ATR_PERIOD else None
    floor = atr_floor(price, market)
    if atr_value is None or atr_value < floor:
        atr_value = max(abs(price) * 0.0015, floor)
    pivots = swings(candles, 2) if len(candles) >= 5 else []
    rsi_values = rsi([c.close for c in candles], RSI_PERIOD)
    sweep = find_sweep(candles, pivots, atr_value, market) if pivots else None
    div_buy = find_divergence(pivots, rsi_values, "achat") if pivots else None
    div_sell = find_divergence(pivots, rsi_values, "vente") if pivots else None
    w_pat = find_wm(candles, pivots, atr_value, "achat") if pivots else None
    m_pat = find_wm(candles, pivots, atr_value, "vente") if pivots else None
    trend, ema_level = trend_vs_ema(context, price)

    def pattern_of(direction: str) -> WMPattern | None:
        return w_pat if direction == "achat" else m_pat

    def div_of(direction: str) -> Divergence | None:
        return div_buy if direction == "achat" else div_sell

    def is_full(direction: str) -> bool:
        pattern = pattern_of(direction)
        return bool(
            pattern
            and pattern.confirmed
            and div_of(direction)
            and sweep
            and sweep.direction == direction
            and trend == direction
        )

    def names_for(direction: str) -> list[str]:
        found: list[str] = []
        if sweep and sweep.direction == direction:
            found.append("Sweep")
        if div_of(direction):
            found.append("Divergence RSI")
        pattern = pattern_of(direction)
        if pattern:
            state = "confirmé" if pattern.confirmed else "en formation"
            found.append(f"{pattern.kind} {state}")
        if trend == direction:
            found.append(f"Tendance EMA50 {htf}")
        return found

    if is_full("achat"):
        direction, score = "achat", "A"
    elif is_full("vente"):
        direction, score = "vente", "A"
    else:
        buy_n = len(names_for("achat"))
        sell_n = len(names_for("vente"))
        if buy_n >= 2 and buy_n > sell_n:
            direction, score = "achat", "B"
        elif sell_n >= 2 and sell_n > buy_n:
            direction, score = "vente", "B"
        elif buy_n >= 2 and sell_n >= 2:
            if trend in ("achat", "vente"):
                direction = trend
            elif w_pat or m_pat:
                direction = (w_pat or m_pat).direction  # type: ignore[union-attr]
            else:
                direction = "achat"
            score = "B"
        else:
            score = "C"
            if trend in ("achat", "vente"):
                direction = trend
            elif w_pat or m_pat:
                direction = (w_pat or m_pat).direction  # type: ignore[union-attr]
            elif sweep:
                direction = sweep.direction
            elif div_buy or div_sell:
                direction = (div_buy or div_sell).direction  # type: ignore[union-attr]
            else:
                direction = "achat"

    confluences = names_for(direction)
    pattern = pattern_of(direction)
    follow_until = now + timeframe_delta(timeframe) * EXPIRY_BARS
    if score == "A":
        entry = round_price(price, market)
        order_type = "marché"
        level_label = "Clôture"
        structure = _invalidation(direction, pattern, sweep, candles)
    else:
        entry, order_type, level_label, structure = _pending(
            direction, price, pattern, sweep, pivots, ema_level, atr_value, htf, market
        )
        entry = _nudge_entry(direction, order_type, round_price(entry, market), round_price(price, market), market)
    # Fenêtre de suivi : elle sert à lire plus tard TP, SL ou expiration.
    expiry = follow_until

    sl = stop_price(direction, entry, structure, atr_value, market)
    dist = round_price(abs(entry - sl), market)
    if dist <= 0:
        dist = round_price(max(0.6 * atr_value, atr_floor(entry, market)), market)
        sl = round_price(entry - dist, market) if direction == "achat" else round_price(entry + dist, market)
    tp = take_profit(direction, entry, sl, r_multiple, market)
    quote = compute_lot(risk_eur, dist, eurusd, contract=contract)

    missing = _missing(direction, sweep, div_of(direction), pattern, trend, htf) if score != "A" else []
    reason = _reason(
        score=score,
        direction=direction,
        timeframe=timeframe,
        higher_tf=htf,
        pattern=pattern,
        order_type=order_type,
        level_label=level_label,
        entry=entry,
        r_multiple=r_multiple,
        confluences=confluences,
        missing=missing,
        trend=trend,
    )
    warnings: list[str] = []
    if is_demo:
        warnings.append("Ces chiffres viennent de bougies enregistrées, pas du marché en direct.")
    if quote.warning:
        warnings.append(quote.warning)
    if trend == "neutre":
        warnings.append(f"Tendance EMA50 {htf} neutre ou indisponible.")
    if len(candles) < 30:
        warnings.append("Peu de bougies : le plan s'appuie sur un historique court.")

    labels = {"A": "Complet", "B": "Partiel", "C": "Faible"}
    return TradePlan(
        market=market,
        timeframe=timeframe,
        higher_timeframe=htf,
        score=score,
        score_label=labels[score],
        direction=direction,
        order_type=order_type,
        entry=entry,
        stop_loss=sl,
        take_profit=tp,
        r_multiple=r_multiple,
        sl_distance=dist,
        lot=quote.lot,
        risk_eur=quote.risk_eur,
        risk_eur_requested=quote.requested_eur,
        expiry=expiry,
        reason=reason,
        trend=trend,
        ema50=ema_level,
        level_label=level_label,
        confluences=confluences,
        missing=missing,
        source_label=source_label,
        is_demo=is_demo,
        warnings=warnings,
        eurusd=eurusd,
    )


def _invalidation(
    direction: str,
    pattern: WMPattern | None,
    sweep: Sweep | None,
    candles: list[Candle],
) -> float:
    recent = candles[-15:]
    if direction == "achat":
        vals: list[float] = []
        if pattern and pattern.direction == "achat":
            vals.append(min(pattern.extreme_a, pattern.extreme_b))
        if sweep and sweep.direction == "achat":
            vals.append(sweep.extreme)
        if not vals:
            vals.append(min(c.low for c in recent))
        return min(vals)
    vals = []
    if pattern and pattern.direction == "vente":
        vals.append(max(pattern.extreme_a, pattern.extreme_b))
    if sweep and sweep.direction == "vente":
        vals.append(sweep.extreme)
    if not vals:
        vals.append(max(c.high for c in recent))
    return max(vals)


def _pending(
    direction: str,
    price: float,
    pattern: WMPattern | None,
    sweep: Sweep | None,
    pivots: list[Swing],
    ema_level: float | None,
    atr_value: float,
    higher_tf: str,
    market: str = "XAUUSD",
) -> tuple[float, str, str, float]:
    """Ordre en attente : stop sur le milieu s'il reste à casser, sinon limite."""
    gap = tick_size(market) * 2
    if pattern and not pattern.confirmed:
        if direction == "achat" and pattern.midpoint > price + gap:
            structure = min(pattern.extreme_a, pattern.extreme_b)
            return pattern.midpoint, "stop", f"Milieu du {pattern.kind}", structure
        if direction == "vente" and pattern.midpoint < price - gap:
            structure = max(pattern.extreme_a, pattern.extreme_b)
            return pattern.midpoint, "stop", f"Milieu du {pattern.kind}", structure

    if direction == "achat":
        below: list[tuple[float, str, float]] = []
        for pivot in pivots:
            if pivot.kind == "low" and pivot.price < price - gap:
                below.append((pivot.price, "Creux récent", pivot.price))
        if sweep and sweep.direction == "achat" and sweep.level < price - gap:
            below.append((sweep.level, "Zone de sweep", min(sweep.extreme, sweep.level)))
        if ema_level is not None and ema_level < price - gap:
            below.append((ema_level, f"EMA50 {higher_tf}", ema_level))
        if below:
            entry, label, structure = max(below, key=lambda item: item[0])
            return entry, "limite", label, structure
        above = [
            (p.price, "Sommet récent")
            for p in pivots
            if p.kind == "high" and p.price > price + gap
        ]
        if above:
            entry, label = min(above, key=lambda item: item[0])
            lows = [p.price for p in pivots if p.kind == "low"]
            structure = min(lows) if lows else entry - atr_value
            return entry, "stop", label, structure
        entry = price - 0.5 * atr_value
        return entry, "limite", "Sous le cours", entry

    above_sell: list[tuple[float, str, float]] = []
    for pivot in pivots:
        if pivot.kind == "high" and pivot.price > price + gap:
            above_sell.append((pivot.price, "Sommet récent", pivot.price))
    if sweep and sweep.direction == "vente" and sweep.level > price + gap:
        above_sell.append((sweep.level, "Zone de sweep", max(sweep.extreme, sweep.level)))
    if ema_level is not None and ema_level > price + gap:
        above_sell.append((ema_level, f"EMA50 {higher_tf}", ema_level))
    if above_sell:
        entry, label, structure = min(above_sell, key=lambda item: item[0])
        return entry, "limite", label, structure
    below_sell = [
        (p.price, "Creux récent")
        for p in pivots
        if p.kind == "low" and p.price < price - gap
    ]
    if below_sell:
        entry, label = max(below_sell, key=lambda item: item[0])
        highs = [p.price for p in pivots if p.kind == "high"]
        structure = max(highs) if highs else entry + atr_value
        return entry, "stop", label, structure
    entry = price + 0.5 * atr_value
    return entry, "limite", "Au-dessus du cours", entry


def _nudge_entry(direction: str, order_type: str, entry: float, price: float, market: str = "XAUUSD") -> float:
    tick = tick_size(market)
    if order_type == "limite" and direction == "achat" and entry >= price:
        return round_price(price - tick, market)
    if order_type == "limite" and direction == "vente" and entry <= price:
        return round_price(price + tick, market)
    if order_type == "stop" and direction == "achat" and entry <= price:
        return round_price(price + tick, market)
    if order_type == "stop" and direction == "vente" and entry >= price:
        return round_price(price - tick, market)
    return entry


def _missing(direction, sweep, div, pattern, trend, higher_tf) -> list[str]:
    missing: list[str] = []
    if not (sweep and sweep.direction == direction):
        missing.append("sweep de liquidité")
    if not div:
        missing.append("divergence RSI")
    if not (pattern and pattern.confirmed):
        missing.append("clôture au-delà du milieu")
    if trend != direction:
        missing.append(f"tendance EMA50 {higher_tf}")
    return missing


def _reason(
    *,
    score: str,
    direction: str,
    timeframe: str,
    higher_tf: str,
    pattern: WMPattern | None,
    order_type: str,
    level_label: str,
    entry: float,
    r_multiple: float,
    confluences: list[str],
    missing: list[str],
    trend: str,
) -> str:
    side = "au-dessus" if trend == "achat" else "en dessous" if trend == "vente" else "près"
    if score == "A" and pattern:
        return (
            f"Plan d'analyse complet en {timeframe} : sweep de liquidité, divergence RSI "
            f"et clôture au-delà du milieu du {pattern.kind}. "
            f"Tendance {higher_tf} {side} de l'EMA50. "
            f"Idée à étudier au marché, suivie {EXPIRY_BARS} bougies."
        )
    where = _level_phrase(level_label)
    if score == "B":
        have = ", ".join(confluences) if confluences else "peu d'éléments"
        lack = ", ".join(missing) if missing else "la confirmation finale"
        return (
            f"Confluence partielle en {timeframe} ({have}). "
            f"Il manque : {lack}. "
            f"Idée à étudier : ordre {order_type} sur {where} à {fr_price(entry)}, "
            f"objectif {fr_r(r_multiple)}, suivi {EXPIRY_BARS} bougies."
        )
    return (
        f"Pas de plan d'analyse complet en {timeframe}. "
        f"Idée à étudier : ordre {order_type} sur {where} à {fr_price(entry)}, "
        f"stop au-delà de la structure, objectif {fr_r(r_multiple)}. "
        f"Suivi {EXPIRY_BARS} bougies {timeframe}."
    )


def _level_phrase(label: str) -> str:
    fixed = {
        "Clôture": "la clôture",
        "Creux récent": "le creux récent",
        "Sommet récent": "le sommet récent",
        "Zone de sweep": "la zone de sweep",
        "Sous le cours": "un niveau sous le cours",
        "Au-dessus du cours": "un niveau au-dessus du cours",
    }
    if label in fixed:
        return fixed[label]
    if label.startswith("Milieu du "):
        return "le milieu du " + label.removeprefix("Milieu du ")
    if label.startswith("EMA50"):
        return "l'" + label
    return label


def _order_label(order_type: str) -> str:
    return {"marché": "Au marché", "limite": "Limite", "stop": "Stop"}.get(order_type, order_type)
