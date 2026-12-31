"""Gann data layer (iTick; independent of liq.py / a2.py).  Brent CFD = 'UKOIL' (forex product, region GB).
kType 2 = 5-minute candles, kType 5 = 1-hour candles (both verified by the spacing of the candles).  4H candles are built from 1H (anchors.h4_from_h1).
Candle time = candle OPEN time, UTC.  Secret: ITICK_KEY2 (falls back to ITICK_KEY).  The key never appears in an error message."""
import os
import pandas as pd
import requests

HOST = "https://api-free.itick.org"
KTYPE = {"5M": 2, "1H": 5}
SYMBOLS = {"BRENT": {"product": "forex", "region": "GB", "code": "UKOIL"}}

def _key():
    return os.getenv("ITICK_KEY2") or os.getenv("ITICK_KEY") or ""

def mask(text):
    k = _key()
    return str(text).replace(k, "***") if k else str(text)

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
    s, key = SYMBOLS[symbol], _key()
    if key:
        try:
            r = get(f"{HOST}/{s['product']}/kline",
                    params={"region": s["region"], "code": s["code"],
                            "kType": KTYPE[tf], "limit": limit},
                    headers={"accept": "application/json", "token": key}, timeout=30)
            try:
                j = r.json()
            except ValueError:
                raise RuntimeError(f"iTick HTTP {r.status_code}, not JSON") from None
            if r.status_code == 200 and isinstance(j, dict) and j.get("code") == 0 and j.get("data"):
                data = j["data"]
                if isinstance(data, dict):
                    data = data.get("list") or data.get("data") or data.get("items") or []
                df = pd.DataFrame(data)
                for c in ("t", "o", "h", "l", "c"):
                    if c not in df.columns:
                        raise RuntimeError("iTick answer has no column " + c)
                t = pd.to_numeric(df["t"], errors="coerce")
                df.index = pd.to_datetime(t.where(t > 1e11, t * 1000), unit="ms", utc=True)
                df = df.rename(columns={"o": "Open", "h": "High", "l": "Low", "c": "Close"})[["Open", "High", "Low", "Close"]]
                df = df.apply(pd.to_numeric, errors="coerce").dropna()
                df = df[~df.index.duplicated(keep="last")].sort_index()
                df.attrs["source"] = "iTick"
                if len(df) >= min(100, int(limit)):
                    print(f"{symbol} {tf}: iTick | {len(df)} candles | {df.index[-1]}")
                    return df.tail(int(limit)).astype(float)
                raise RuntimeError(f"iTick returned only {len(df)} candles")
            raise RuntimeError(f"iTick HTTP {r.status_code}: {str(j)[:180]}")
        except Exception as e:
            print(f"{symbol} {tf}: iTick unavailable ({type(e).__name__}); trying Yahoo BZ=F")
    else:
        print(f"{symbol} {tf}: iTick key missing; trying Yahoo BZ=F")
    df = _yahoo_fetch(symbol, tf, limit, get=get)
    print(f"{symbol} {tf}: Yahoo Finance BZ=F fallback | {len(df)} candles | {df.index[-1]}")
    return df
