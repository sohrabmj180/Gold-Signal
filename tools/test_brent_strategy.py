"""Safe smoke test for Brent feed + liquidity strategy. Never sends Telegram messages."""
import tempfile
import pandas as pd

import liqx
from brent_feed import fetch_brent_ohlc

frame = fetch_brent_ohlc("5M", limit=800)
assert len(frame) >= 250
assert frame.index.is_monotonic_increasing
assert frame.index.tz is not None
assert frame[["Open", "High", "Low", "Close"]].notna().all().all()

with tempfile.TemporaryDirectory(prefix="brent-shadow-") as workdir:
    result = liqx.run_one(
        "brent",
        now=pd.Timestamp.now(tz="UTC"),
        fetch=lambda: frame,
        tg_fn=None,  # liqx enforces shadow delivery for Brent
        workdir=workdir,
    )
    assert result["market_open"] is True, result
    assert result["price"] is not None and result["price"] > 0
    print(
        "BRENT_STRATEGY_SMOKE_OK "
        f"price={result['price']:.3f} "
        f"signals={len(result['signals'])} "
        f"last_candle={result['last_candle_utc']}"
    )
