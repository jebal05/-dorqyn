"""Issues lues sur les bougies d'après, et agrégats par score."""

from datetime import datetime, timedelta, timezone

from app.engine.indicators import Candle
from app.engine.outcomes import resolve_outcome, summarize

START = datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc)


def bar(hours, low, high, close=None):
    close = high if close is None else close
    open_ = close
    return Candle(START + timedelta(hours=hours), open_, high, low, close)


def resolve(**kwargs):
    base = dict(
        direction="achat",
        order_type="marché",
        entry=100.0,
        stop_loss=99.0,
        take_profit=102.0,
        r_multiple=2.0,
        opened_at=START,
        follow_until=START + timedelta(hours=8),
        now=START + timedelta(hours=9),
        candles=[],
    )
    base.update(kwargs)
    return resolve_outcome(**base)


def test_tp_before_sl_pays_r():
    candles = [bar(0, 99.5, 101), bar(1, 99.5, 102.4)]
    outcome = resolve(candles=candles)
    assert outcome.code == "tp"
    assert outcome.r_result == 2.0


def test_sl_hit():
    outcome = resolve(candles=[bar(0, 98.5, 100.5)])
    assert outcome.code == "sl"
    assert outcome.r_result == -1.0


def test_same_candle_tp_and_sl_counts_as_sl():
    outcome = resolve(candles=[bar(0, 98.0, 103.0)])
    assert outcome.code == "sl"


def test_neither_level_expires_at_zero_r():
    candles = [bar(i, 99.4, 101.2) for i in range(8)]
    outcome = resolve(candles=candles)
    assert outcome.code == "expire"
    assert outcome.r_result == 0.0


def test_still_open_when_the_window_is_not_over():
    outcome = resolve(candles=[bar(0, 99.5, 100.5)], now=START + timedelta(hours=1))
    assert outcome.code == "en_cours"
    assert outcome.r_result is None


def test_buy_limit_not_filled_expires():
    candles = [bar(i, 99.5, 101) for i in range(8)]
    outcome = resolve(order_type="limite", entry=99.0, stop_loss=98.0, take_profit=101.0, candles=candles)
    assert outcome.code == "expire"


def test_buy_limit_then_tp():
    candles = [bar(0, 98.7, 100.2, 99.2), bar(2, 99.0, 101.5, 101.2)]
    outcome = resolve(
        order_type="limite",
        entry=99.0,
        stop_loss=98.0,
        take_profit=101.0,
        candles=candles,
    )
    assert outcome.code == "tp"
    assert outcome.r_result == 2.0


def test_sell_market_tp():
    candles = [bar(1, 97.5, 100.2, 98.0)]
    outcome = resolve(
        direction="vente",
        entry=100.0,
        stop_loss=101.0,
        take_profit=98.0,
        candles=candles,
    )
    assert outcome.code == "tp"


def test_summarize_win_rate_and_r_per_score():
    rows = [
        {"score": "A", "timeframe": "H1", "outcome": "tp", "r_result": 2.0, "is_demo": False},
        {"score": "A", "timeframe": "H1", "outcome": "sl", "r_result": -1.0, "is_demo": False},
        {"score": "A", "timeframe": "M15", "outcome": "expire", "r_result": 0.0, "is_demo": False},
        {"score": "A", "timeframe": "H1", "outcome": "en_cours", "r_result": None, "is_demo": False},
        {"score": "A", "timeframe": "H1", "outcome": "tp", "r_result": 2.0, "is_demo": True},
        {"score": "C", "timeframe": "M15", "outcome": "sl", "r_result": -1.0, "is_demo": False},
    ]
    stats = summarize(rows)
    bucket = stats["by_score"]["A"]
    assert bucket["tp"] == 1
    assert bucket["sl"] == 1
    assert bucket["expire"] == 1
    assert bucket["en_cours"] == 1
    assert bucket["non_suivi"] == 1
    assert bucket["decided"] == 3
    assert abs(bucket["win_rate"] - 1 / 3) < 1e-9
    assert abs(bucket["avg_r"] - (2 - 1 + 0) / 3) < 1e-9
    assert stats["by_score"]["C"]["win_rate"] == 0
    assert stats["by_timeframe"]["M15"]["sl"] == 1
    assert stats["by_timeframe"]["M15"]["expire"] == 1
