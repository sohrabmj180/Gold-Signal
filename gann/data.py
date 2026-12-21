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

def fetch(symbol, tf, limit, get=requests.get):
    s, key = SYMBOLS[symbol], _key()
    if not key:
        raise RuntimeError("ITICK_KEY2 / ITICK_KEY is not set")
    try:
        r = get(f"{HOST}/{s['product']}/kline", params={"region": s["region"], "code": s["code"], "kType": KTYPE[tf], "limit": limit},
                headers={"accept": "application/json", "token": key}, timeout=30)
    except requests.RequestException as e:
        raise RuntimeError("iTick request failed: " + type(e).__name__) from None
    try:
        j = r.json()
    except ValueError:
        raise RuntimeError(f"iTick HTTP {r.status_code}, not JSON") from None
    if r.status_code != 200 or not isinstance(j, dict) or j.get("code") != 0:
        raise RuntimeError(mask(f"iTick error HTTP {r.status_code}: {str(j)[:200]}"))
    data = j.get("data")
    if not data:
        raise RuntimeError("iTick returned no candles")
    df = pd.DataFrame(data)
    for c in ("t", "o", "h", "l", "c"):
        if c not in df.columns:
            raise RuntimeError("iTick answer has no column " + c)
    t = df["t"].astype("int64")
    df.index = pd.to_datetime(t.where(t > 1e11, t * 1000), unit="ms", utc=True)
    df = df.rename(columns={"o": "Open", "h": "High", "l": "Low", "c": "Close"})[["Open", "High", "Low", "Close"]]
    return df.astype(float).sort_index()[lambda x: ~x.index.duplicated(keep="last")]
