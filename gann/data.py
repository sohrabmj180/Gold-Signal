"""Gann Brent data layer: Biquote UKOIL OTC CFD, UTC candles, public API."""
import numpy as np
import pandas as pd
import requests

BIQUOTE_OHLC = "https://biquote.io/api/UKOIL/ohlc"


def _biquote_fetch(tf, limit, get=requests.get):
    tf = str(tf).upper().strip()
    interval = {"5M": "5m", "1H": "1h"}.get(tf)
    if interval is None:
        raise RuntimeError("Unsupported Biquote timeframe: " + tf)
    try:
        r = get(
            BIQUOTE_OHLC,
            params={"interval": interval, "limit": 1000},
            headers={"User-Agent": "Mozilla/5.0 (compatible; ZMAXGlobal/1.0)",
                     "Accept": "application/json"},
            timeout=25,
        )
    except requests.RequestException as e:
        raise RuntimeError("Biquote Brent request failed: " + type(e).__name__) from None
    if r.status_code != 200:
        raise RuntimeError(f"Biquote Brent HTTP {r.status_code}")
    try:
        payload = r.json()
    except ValueError:
        raise RuntimeError("Biquote Brent returned invalid JSON") from None
    if str(payload.get("symbol", "")).upper() != "UKOIL":
        raise RuntimeError("Biquote returned an unexpected symbol")
    if str(payload.get("interval", "")).lower() != interval:
        raise RuntimeError("Biquote returned an unexpected timeframe")

    rows = []
    for bar in payload.get("bars") or []:
        # Keep only completed candles; the current candle is not final OHLC.
        if bar.get("isOpen") is True:
            continue
        try:
            ts = pd.Timestamp(bar["openTime"])
            ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
            vals = [float(bar[k]) for k in ("open", "high", "low", "close")]
            if not all(np.isfinite(v) and v > 0 for v in vals):
                continue
            o, h, l, c = vals
            if h < max(o, c, l) or l > min(o, c, h):
                continue
            rows.append((ts, o, h, l, c))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    if not rows:
        raise RuntimeError(f"Biquote returned no closed Brent {interval} candles")

    df = pd.DataFrame(rows, columns=["Time", "Open", "High", "Low", "Close"])
    df = df.set_index("Time")
    df = df[~df.index.duplicated(keep="last")].sort_index()
    if limit and int(limit) > 0:
        df = df.tail(int(limit))
    if len(df) < 20:
        raise RuntimeError(f"Not enough Biquote Brent {interval} candles: {len(df)}")
    df.attrs["source"] = "Biquote UKOIL CFD"
    print(f"BRENT {tf}: Biquote UKOIL CFD | {len(df)} closed candles | Latest: {df.index[-1]}")
    return df.astype(float)


def fetch(symbol, tf, limit, get=requests.get):
    """Biquote UKOIL CFD only; no iTick or Yahoo futures fallback."""
    if str(symbol).upper() != "BRENT":
        raise RuntimeError("Unsupported instrument: " + str(symbol))
    return _biquote_fetch(tf, limit, get=get)
