"""Arrondi et plancher d'ATR par symbole : un change, un indice."""

from app.engine.risk import stop_price, take_profit
from app.engine.ticks import atr_floor, round_price, tick_size


def test_fx_rounding_and_atr_floor():
    assert tick_size("EURUSD") == 0.00001
    assert tick_size("USDJPY") == 0.001
    assert round_price(1.087654, "EURUSD") == 1.08765
    assert round_price(151.2346, "USDJPY") == 151.235
    floor = atr_floor(1.08765, "EURUSD")
    assert 0.00001 < floor < 0.001
    sl = stop_price("achat", 1.08765, 1.08650, 0.00080, market="EURUSD")
    assert 0 < 1.08765 - sl < 0.01
    assert round_price(sl, "EURUSD") == sl
    tp = take_profit("achat", 1.08765, sl, 2, market="EURUSD")
    assert round_price(tp, "EURUSD") == tp


def test_index_tick_and_atr_floor():
    assert tick_size("NAS100") == 0.25
    assert round_price(21500.37, "NAS100") == 21500.25
    floor = atr_floor(21500.0, "NAS100")
    assert floor >= 0.25
    assert floor < 50
    sl = stop_price("achat", 21500.00, 21480.00, 15.0, market="NAS100")
    assert sl < 21480
    assert abs(sl * 4 - round(sl * 4)) < 1e-8
    tp = take_profit("achat", 21500.00, sl, 2, market="NAS100")
    assert abs(tp * 4 - round(tp * 4)) < 1e-8
