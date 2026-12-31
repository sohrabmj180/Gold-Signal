"""Shared Brent CFD feed: FXEmpire's OANDA BCO/USD completed candles."""
from datetime import datetime, timezone

import pandas as pd
import requests

FXEMPIRE_CANDLES = "https://p.fxempire.com/oanda/candles/latest"
INSTRUMENT = "BCO/USD"
GRANULARITIES = {"5M": ("M5", 5), "15M": ("M15", 15), "1H": ("H1", 60)}


def fetch_oanda_cfd_ohlc(instrument, tf="5M", limit=800, get=requests.get):
    """Return validated, completed FXEmpire/OANDA CFD OHLC candles in UTC."""
    instrument = str(instrument).upper().strip().replace("_", "/")
    key = str(tf).upper().strip()
    if key not in GRANULARITIES:
        raise RuntimeError("Unsupported OANDA CFD timeframe: " + key)
    granularity, minutes = GRANULARITIES[key]
    expected = {instrument, instrument.replace("/", "_")}
    try:
        response = get(
            FXEMPIRE_CANDLES,
            params={
                "instrument": instrument,
                "granularity": granularity,
                "count": min(max(int(limit or 800), 250), 800),
                "alignmentTimezone": "UTC",
            },
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; ZMAXGlobal/1.0)",
                "Accept": "application/json",
            },
            timeout=30,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"FXEmpire {instrument} request failed: " + type(exc).__name__) from None
    if response.status_code != 200:
        raise RuntimeError(f"FXEmpire {instrument} HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError(f"FXEmpire {instrument} returned invalid JSON") from None
    if payload.get("instrument") not in expected:
        raise RuntimeError(f"FXEmpire returned unexpected instrument for {instrument}")
    if payload.get("granularity") != granularity:
        raise RuntimeError(f"FXEmpire returned unexpected timeframe for {instrument}")

    rows = []
    invalid = 0
    for candle in payload.get("candles") or []:
        if candle.get("complete") is not True:
            continue
        try:
            stamp = datetime.fromisoformat(candle["time"].replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            mid = candle["mid"]
            o, h, low, close = (float(mid[k]) for k in ("o", "h", "l", "c"))
            if min(o, h, low, close) <= 0 or h < max(o, low, close) or low > min(o, h, close):
                invalid += 1
                continue
            rows.append((pd.Timestamp(stamp).tz_convert("UTC"), o, h, low, close))
        except (KeyError, TypeError, ValueError, AttributeError):
            invalid += 1

    if invalid:
        print(f"{instrument} {granularity}: ignored {invalid} malformed candles")
    if not rows:
        raise RuntimeError(f"FXEmpire returned no valid completed {instrument} {granularity} candles")
    frame = pd.DataFrame(rows, columns=["Time", "Open", "High", "Low", "Close"])
    frame = frame.drop_duplicates(subset=["Time"], keep="last").set_index("Time").sort_index()
    frame = frame.tail(int(limit)) if limit and int(limit) > 0 else frame

    last_close_time = frame.index[-1] + pd.Timedelta(minutes=minutes)
    lag_seconds = (pd.Timestamp.now(tz="UTC") - last_close_time).total_seconds()
    max_lag = max(minutes * 60 * 3, 900)
    if lag_seconds < -60 or lag_seconds > max_lag:
        raise RuntimeError(
            f"FXEmpire {instrument} {granularity} feed stale/out of range: "
            f"last candle {frame.index[-1]} UTC, lag {lag_seconds:.0f}s"
        )
    if len(frame) < 250:
        raise RuntimeError(f"Not enough FXEmpire {instrument} {granularity} candles: {len(frame)} < 250")
    frame.attrs["source"] = f"FXEmpire/OANDA {instrument} CFD"
    print(
        f"{instrument} {granularity}: FXEmpire/OANDA | {len(frame)} closed candles | "
        f"Latest close: {frame['Close'].iloc[-1]:.3f} | lag: {lag_seconds:.0f}s"
    )
    return frame.astype(float)


def fetch_brent_ohlc(tf="5M", limit=800, get=requests.get):
    """Backward-compatible Brent wrapper."""
    return fetch_oanda_cfd_ohlc(INSTRUMENT, tf=tf, limit=limit, get=get)
