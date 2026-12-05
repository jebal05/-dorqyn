"""Registre des marchés.

Seul l'or est actif. Les autres noms sont reconnus pour répondre
poliment qu'ils ne sont pas encore disponibles — ils ne sont pas cotés.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Market:
    symbol: str
    name: str
    enabled: bool
    contract_size: float
    aliases: tuple[str, ...]


GOLD = Market(
    symbol="XAUUSD",
    name="Or",
    enabled=True,
    contract_size=100.0,
    aliases=("xauusd", "xau", "gold", "or"),
)

# Réservés pour plus tard. `enabled=False` : on les reconnaît, on ne les analyse pas.
_LATER: tuple[Market, ...] = (
    Market("BTCUSD", "le bitcoin", False, 1.0, ("btcusd", "bitcoin", "btc")),
    Market("ETHUSD", "l'ethereum", False, 1.0, ("ethusd", "ethereum", "eth")),
    Market("SOLUSD", "solana", False, 1.0, ("solusd", "solana")),
    Market("DOGEUSD", "dogecoin", False, 1.0, ("dogeusd", "dogecoin", "doge")),
    Market("EURUSD", "l'euro-dollar", False, 100_000.0, ("eurusd",)),
    Market("GBPUSD", "la livre-dollar", False, 100_000.0, ("gbpusd", "cable")),
    Market("USDJPY", "le dollar-yen", False, 100_000.0, ("usdjpy",)),
    Market("USDCHF", "le dollar-franc", False, 100_000.0, ("usdchf",)),
    Market("AUDUSD", "l'aussie", False, 100_000.0, ("audusd",)),
    Market("USDCAD", "le dollar-cad", False, 100_000.0, ("usdcad",)),
    Market("NAS100", "le Nasdaq", False, 1.0, ("nas100", "nasdaq", "us100")),
    Market("US30", "le Dow", False, 1.0, ("us30", "dj30", "dow")),
    Market("GER40", "le DAX", False, 1.0, ("ger40", "dax")),
    Market("SPX500", "le S&P 500", False, 1.0, ("spx", "sp500", "us500")),
    Market("XAGUSD", "l'argent", False, 5000.0, ("xagusd", "silver", "l'argent", "l argent")),
    Market("WTI", "le pétrole", False, 100.0, ("wti", "usoil", "petrole", "brent", "ukoil")),
    Market("CRYPTO", "une crypto", False, 1.0, ("crypto", "cryptos", "cryptomonnaie", "cryptomonnaies")),
)


class MarketRegistry:
    def __init__(self, markets: tuple[Market, ...] | None = None) -> None:
        self.markets = markets if markets is not None else (GOLD, *_LATER)

    def enabled(self) -> list[Market]:
        return [m for m in self.markets if m.enabled]

    def get(self, symbol: str) -> Market:
        for market in self.markets:
            if market.symbol == symbol and market.enabled:
                return market
        raise KeyError(symbol)


def default_registry() -> MarketRegistry:
    return MarketRegistry()
