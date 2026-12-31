"""Gann data layer. Yahoo Finance Brent futures (BZ=F) only; iTick is disabled.\n4H candles are built from 1H (anchors.h4_from_h1). Candle time is UTC."""
import pandas as pd
import requests

def _yahoo_fetch(symbol, tf, limit, get=requests.get):
    """Public Yahoo chart fallback; BZ=F is the Brent futures benchmark."""
    interval = "5m" if tf == "5M" else "1h"
    period = "5d" if tf == "5M" else "60d"
    try:
        r = get("https://query1.finance.yahoo.com/v8/finance/chart/BZ%3DF",
                params={"range": period, "interval": interval, "events": "history",
                        "includePrePost": "false"},
                headers={"User-Agent": "Mozilla/5.0 (compatible; ZMAXGlobal/1.0)",
                         "Accept": "application/json"}, timeout=25)
    except requests.RequestException as e:
        raise RuntimeError("Yahoo fallback request failed: " + type(e).__name__) from None
    if r.status_code != 200:
        raise RuntimeError(f"Yahoo Brent fallback HTTP {r.status_code}")
    try:
        payload = r.json()
    except ValueError:
        raise RuntimeError("Yahoo Brent fallback returned invalid JSON") from None
    chart = payload.get("chart", {})
    if chart.get("error") or not chart.get("result"):
        raise RuntimeError("Yahoo Brent futures returned no data")
    result = chart["result"][0]
    quote = result.get("indicators", {}).get("quote", [{}])[0]
    rows = []
    for i, ts in enumerate(result.get("timestamp") or []):
        try:
            vals = [quote[k][i] for k in ("open", "high", "low", "close")]
            if any(v is None for v in vals):
                continue
            o, h, l, c = map(float, vals)
            if not all(pd.notna(v) for v in (o, h, l, c)):
                continue
            if h < max(o, c, l) or l > min(o, c, h):
                continue
            rows.append((ts, o, h, l, c))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    if not rows:
        raise RuntimeError("Yahoo Brent futures returned no valid OHLC candles")
    df = pd.DataFrame(rows, columns=["t", "Open", "High", "Low", "Close"])
    df.index = pd.to_datetime(df.pop("t"), unit="s", utc=True)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.tail(int(limit)).astype(float)
    df.attrs["source"] = "Yahoo BZ=F"
    return df

def fetch(symbol, tf, limit, get=requests.get):
    """Yahoo Finance only. No iTick API calls or credentials are used."""
    if str(symbol).upper() != "BRENT":
        raise RuntimeError("Unsupported instrument: " + str(symbol))
    df = _yahoo_fetch(symbol, tf, limit, get=get)
    print(f"{symbol} {tf}: Yahoo Finance BZ=F | {len(df)} candles | {df.index[-1]}")
    return df
