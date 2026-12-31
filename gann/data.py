"""Gann Brent data layer: FXEmpire/OANDA BCO/USD CFD, UTC completed candles."""
from brent_feed import fetch_brent_ohlc


def fetch(symbol, tf, limit, get=None):
    """FXEmpire/OANDA BCO/USD CFD only; no Biquote or Yahoo fallback."""
    if str(symbol).upper() != "BRENT":
        raise RuntimeError("Unsupported instrument: " + str(symbol))
    return fetch_brent_ohlc(tf=tf, limit=limit, **({"get": get} if get is not None else {}))
