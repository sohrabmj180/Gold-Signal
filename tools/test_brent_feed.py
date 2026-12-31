import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from brent_feed import fetch_brent_ohlc

for timeframe in ("5M", "1H"):
    frame = fetch_brent_ohlc(timeframe, limit=800)
    print(f"TEST_OK timeframe={timeframe} rows={len(frame)} latest={frame.index[-1].isoformat()} close={frame['Close'].iloc[-1]:.3f} source={frame.attrs.get('source')}")
