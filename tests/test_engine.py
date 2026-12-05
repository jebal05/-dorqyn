"""Moteur : toujours un plan, math du risque, M15 autorisé, score A/B/C."""

from datetime import datetime, timezone

from app.engine.indicators import Candle, ema, rsi
from app.engine.risk import compute_lot, stop_price, take_profit
from app.engine.rules import TREND_EMA_PERIOD, analyze, inspect_setup
from app.engine.tapes import FINAL_PRICE, drift_signal, pattern_signal, trend_context
from app.engine.timeframes import higher_timeframe

NOW = datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)


def _plan(signal, higher, timeframe, r_multiple=2.0, risk=50.0):
    return analyze(
        signal,
        higher,
        timeframe=timeframe,
        risk_eur=risk,
        r_multiple=r_multiple,
        eurusd=1.087,
        contract=100,
        now=NOW,
    )


def test_rsi_wilder_short_series():
    # Période 3, calculé à la main.
    values = rsi([10, 11, 12, 11, 10], period=3)
    assert values[3] == 100 - 100 / (1 + 2)
    assert abs(values[4] - (100 - 100 / 1.8)) < 1e-9


def test_ema_period_is_50_not_100():
    assert TREND_EMA_PERIOD == 50
    flat = ema([5.0] * 60, 50)
    assert abs(flat[-1] - 5.0) < 1e-9


def test_take_profit_is_r_multiple():
    assert take_profit("achat", 2650, 2640, 2) == 2670
    assert take_profit("achat", 2650, 2640, 3) == 2680
    assert take_profit("vente", 2650, 2660, 2) == 2630


def test_lot_and_risk_math():
    quote = compute_lot(50, 10, 1.087, contract=100)
    assert quote.lot == 0.05
    assert quote.risk_eur == 46.0
    assert quote.raised_to_minimum is False


def test_lot_minimum_warns():
    quote = compute_lot(1, 40, 1.087, contract=100)
    assert quote.lot == 0.01
    assert quote.raised_to_minimum is True
    assert quote.risk_eur > 1


def test_wider_atr_pushes_stop_further():
    near = stop_price("achat", 100, 99, 2)
    far = stop_price("achat", 100, 99, 10)
    assert near < 99
    assert far < near
    sell_near = stop_price("vente", 100, 101, 2)
    sell_far = stop_price("vente", 100, 101, 10)
    assert sell_near > 101
    assert sell_far > sell_near


def test_score_a_is_market_and_stop_beyond_structure():
    signal = pattern_signal("H1", confirm=True, now=NOW)
    higher = trend_context("H4", signal[-1].close, now=NOW)
    plan = _plan(signal, higher, "H1")
    info = inspect_setup(signal, higher, timeframe="H1", now=NOW)
    assert plan.score == "A"
    assert plan.order_type == "marché"
    assert plan.direction == "achat"
    assert plan.timeframe == "H1"
    assert plan.higher_timeframe == "H4"
    assert plan.stop_loss < info["sweep"].extreme
    dist = round(abs(plan.entry - plan.stop_loss), 2)
    assert plan.take_profit == round(plan.entry + 2 * dist, 2)
    assert plan.sl_distance > 11
    assert plan.expiry is not None
    assert "pas d'entrée" not in plan.reason.lower()
    assert "plan d'analyse" in plan.reason.lower()


def test_score_b_is_pending_stop_on_midpoint():
    signal = pattern_signal("M5", confirm=False, now=NOW)
    higher = trend_context("M15", FINAL_PRICE, now=NOW)
    plan = _plan(signal, higher, "M5", r_multiple=3)
    assert plan.score == "B"
    assert plan.order_type == "stop"
    assert plan.direction == "achat"
    dist = round(abs(plan.entry - plan.stop_loss), 2)
    assert plan.take_profit == round(plan.entry + 3 * dist, 2)


def test_score_c_on_drift_and_m15_is_allowed():
    signal = drift_signal("M15", FINAL_PRICE, now=NOW)
    higher = trend_context("M30", FINAL_PRICE, now=NOW)
    plan = _plan(signal, higher, "M15")
    assert plan.timeframe == "M15"
    assert plan.higher_timeframe == "M30"
    assert plan.score == "C"
    assert plan.order_type in {"limite", "stop"}
    assert plan.entry is not None
    assert higher_timeframe("M15") == "M30"
    assert higher_timeframe("D1") == "W1"


def test_flat_and_short_history_still_return_a_plan():
    flat = [
        Candle(NOW, 3800, 3800, 3800, 3800)
        for _ in range(8)
    ]
    # Horodatage distinct, sinon ce n'est pas une série.
    from datetime import timedelta
    flat = [
        Candle(NOW - timedelta(hours=8 - i), 3800, 3800, 3800, 3800)
        for i in range(8)
    ]
    plan = _plan(flat, flat, "H1")
    assert plan.score in {"A", "B", "C"}
    assert plan.order_type in {"marché", "limite", "stop"}
    assert plan.stop_loss != plan.entry
    assert "pas d'entrée" not in plan.reason.lower()

    short = flat[:4]
    brief = _plan(short, short[:2], "H1")
    assert brief.entry is not None
    assert brief.take_profit != brief.entry
