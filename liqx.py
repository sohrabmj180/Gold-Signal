
"""
liqx.py - US30 and NAS100 index signal data.
Data source: Yahoo Finance, 5-minute candles.
US30  = ^DJI
NAS100 = ^NDX

The fetch_itick() name and signature are kept for compatibility
with a2.py. No API key is required.
Gold engine and configuration are not modified.
"""

import os
import sys
import json
import traceback
import datetime as dt

import numpy as np
import pandas as pd
import requests

import config as C
import liq


YAHOO_HOST = "https://query1.finance.yahoo.com/v8/finance/chart/"
ITICK_HOST = "https://api-free.itick.org"

# Use the continuously traded futures contracts as Yahoo fallbacks for US indices.
YAHOO_SYMBOLS = {"US30": "YM=F", "NAS100": "NQ=F", "BRENT": "BZ=F"}
ITICK_SYMBOLS = {
    "US30": ("indices", "US30", "GB"),
    "NAS100": ("indices", "NAS100", "GB"),
    "BRENT": ("forex", "UKOIL", "GB"),
}

def _valid_frame(rows, code, limit):
    if not rows:
        raise RuntimeError(f"No OHLC candles received for {code}")
    df = pd.DataFrame(rows)
    df = df[["Time", "Open", "High", "Low", "Close"]]
    df = df.replace([np.inf, -np.inf], np.nan).dropna()
    for c in ("Open", "High", "Low", "Close"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna()
    df = df[(df["High"] >= df[["Open", "Close", "Low"]].max(axis=1)) &
            (df["Low"] <= df[["Open", "Close", "High"]].min(axis=1))]
    df["Time"] = pd.to_datetime(df["Time"], unit="s", utc=True, errors="coerce")
    df = df.dropna(subset=["Time"]).set_index("Time")
    df = df[~df.index.duplicated(keep="last")].sort_index()
    if limit and int(limit) > 0:
        df = df.tail(int(limit))
    if len(df) < 250:
        raise RuntimeError(f"Not enough candles for {code}: {len(df)}")
    return df[["Open", "High", "Low", "Close"]].astype(float)

def _fetch_itick(code, limit, get=requests.get):
    key = os.getenv("ITICK_KEY2") or os.getenv("ITICK_KEY")
    if not key:
        raise RuntimeError("ITICK_KEY is not configured")
    product, symbol, region = ITICK_SYMBOLS[code]
    url = f"{ITICK_HOST}/{product}/kline"
    r = get(url, params={"region": region, "code": symbol, "kType": 2, "limit": max(300, int(limit))},
            headers={"accept": "application/json", "token": key}, timeout=25)
    if r.status_code != 200:
        raise RuntimeError(f"iTick HTTP {r.status_code} for {code}")
    payload = r.json()
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, dict):
        data = data.get("list") or data.get("data") or data.get("items")
    rows = []
    for item in data or []:
        try:
            ts = float(item.get("t"))
            if ts > 1e11:
                ts /= 1000.0
            rows.append({"Time": ts, "Open": item.get("o"), "High": item.get("h"),
                         "Low": item.get("l"), "Close": item.get("c")})
        except (TypeError, ValueError, AttributeError):
            continue
    return _valid_frame(rows, code, limit)

def _fetch_yahoo(code, limit, get=requests.get):
    symbol = YAHOO_SYMBOLS[code]
    r = get(YAHOO_HOST + symbol, params={"range": "5d", "interval": "5m", "events": "history",
             "includePrePost": "true"}, headers={"User-Agent": "Mozilla/5.0 (compatible; ZMAXGlobal/1.0)",
             "Accept": "application/json"}, timeout=25)
    if r.status_code != 200:
        raise RuntimeError(f"Yahoo HTTP {r.status_code} for {code}")
    payload = r.json()
    chart = payload.get("chart", {})
    if chart.get("error") or not chart.get("result"):
        raise RuntimeError(f"Yahoo returned no data for {code}")
    result = chart["result"][0]
    quote = result.get("indicators", {}).get("quote", [{}])[0]
    rows = []
    for i, ts in enumerate(result.get("timestamp") or []):
        try:
            vals = [quote[k][i] for k in ("open", "high", "low", "close")]
            if any(v is None for v in vals):
                continue
            o, h, l, c = map(float, vals)
            rows.append({"Time": float(ts), "Open": o, "High": h, "Low": l, "Close": c})
        except (IndexError, TypeError, ValueError, KeyError):
            continue
    return _valid_frame(rows, code, limit)

def fetch_itick(code, region=None, limit=800, get=requests.get):
    """Compatibility fetcher: iTick primary, Yahoo futures as fallback for all three instruments."""
    code = str(code).upper().strip()
    if code not in ITICK_SYMBOLS:
        raise RuntimeError("Unsupported instrument: " + code)
    errors = []
    try:
        df = _fetch_itick(code, limit, get=get)
        print(f"{code}: iTick | {len(df)} candles | Latest: {df.index[-1]}")
        return df
    except Exception as e:
        errors.append("iTick: " + type(e).__name__ + " - " + str(e)[:180])
    try:
        df = _fetch_yahoo(code, limit, get=get)
        print(f"{code}: Yahoo futures {YAHOO_SYMBOLS[code]} | {len(df)} candles | Latest: {df.index[-1]}")
        return df
    except Exception as e:
        errors.append("Yahoo: " + type(e).__name__ + " - " + str(e)[:180])
    raise RuntimeError(f"{code} data unavailable; " + " | ".join(errors))


COMMON = {
    "LIQ_ORDER_OFFSET_USD": 0.0,
    "LIQ_PIP_USD": 1.0,
    "LIQ_SL_PIPS": 70,
    "LIQ_TP_PIPS": 50,
    "LIQ_MIN_CANDLES": 120,
    "LIQ_OUTPUTSIZE": 800,
}

PROFILES = {
    "us30": {
        "name": "US30",
        "code": "US30",
        "region": "GB",
        "cfg": dict(
            COMMON,
            LIQ_MIN_DIST=40.0,
            LIQ_MAX_DIST=190.0,
            LIQ_STATE_FILE="us30_state.json",
            LIQ_LOG_FILE="us30_log.csv",
            LIQ_SITE_FILE="us30_signal.json",
        ),
    },

    "nas100": {
        "name": "NAS100",
        "code": "NAS100",
        "region": "GB",
        "cfg": dict(
            COMMON,
            LIQ_MIN_DIST=20.0,
            LIQ_MAX_DIST=100.0,
            LIQ_STATE_FILE="nas100_state.json",
            LIQ_LOG_FILE="nas100_log.csv",
            LIQ_SITE_FILE="nas100_signal.json",
        ),
    },,

    "brent": {
        "name": "BRENT",
        "code": "BRENT",
        "region": "GB",
        "cfg": dict(
            COMMON,
            LIQ_PIP_USD=0.01,
            LIQ_SL_PIPS=70,
            LIQ_TP_PIPS=50,
            LIQ_MIN_DIST=0.40,
            LIQ_MAX_DIST=1.90,
            LIQ_STATE_FILE="brent_state.json",
            LIQ_LOG_FILE="brent_log.csv",
            LIQ_SITE_FILE="brent_signal.json",
        ),
    }
}


def mask(text):
    return liq.mask(str(text))


def fetch_itick(code, region=None, limit=800, get=requests.get):
    """
    Compatibility function:
    Old callers still use fetch_itick(code, region, limit).

    Actual source:
    Yahoo Finance 5-minute OHLC candles.
    """

    code = str(code).upper().strip()

    if code not in YAHOO_SYMBOLS:
        raise RuntimeError("Unsupported index: " + code)

    symbol = YAHOO_SYMBOLS[code]
    url = YAHOO_HOST + symbol

    params = {
        "range": "60d",
        "interval": "5m",
        "events": "history",
        "includePrePost": "false",
    }

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; ZMAXGlobal/1.0)",
        "Accept": "application/json",
    }

    try:
        response = get(
            url,
            params=params,
            headers=headers,
            timeout=25,
        )
    except requests.RequestException as e:
        raise RuntimeError(
            "Yahoo request failed: " + type(e).__name__
        ) from None

    if response.status_code != 200:
        raise RuntimeError(
            f"Yahoo HTTP error: {response.status_code}"
        )

    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("Yahoo returned invalid JSON") from None

    chart = payload.get("chart", {})

    if chart.get("error"):
        error = chart["error"]
        raise RuntimeError(
            "Yahoo error: " + str(error.get("description", error))
        )

    results = chart.get("result")

    if not results:
        raise RuntimeError(
            f"Yahoo returned no data for {code}"
        )

    result = results[0]

    timestamps = result.get("timestamp")

    if not timestamps:
        raise RuntimeError(
            f"No timestamps received for {code}"
        )

    indicators = result.get("indicators", {})
    quote_list = indicators.get("quote", [])

    if not quote_list:
        raise RuntimeError(
            f"No OHLC data received for {code}"
        )

    quote = quote_list[0]

    required = ("open", "high", "low", "close")

    for field in required:
        if field not in quote:
            raise RuntimeError(
                f"Yahoo response missing {field} for {code}"
            )

    rows = []

    for i, timestamp in enumerate(timestamps):

        try:
            o = quote["open"][i]
            h = quote["high"][i]
            l = quote["low"][i]
            c = quote["close"][i]

            if None in (o, h, l, c):
                continue

            o = float(o)
            h = float(h)
            l = float(l)
            c = float(c)

            if not all(np.isfinite(x) for x in (o, h, l, c)):
                continue

            if h < l or h < max(o, c) or l > min(o, c):
                continue

            rows.append({
                "Time": int(timestamp),
                "Open": o,
                "High": h,
                "Low": l,
                "Close": c,
            })

        except (IndexError, TypeError, ValueError):
            continue

    if not rows:
        raise RuntimeError(
            f"No valid OHLC candles for {code}"
        )

    df = pd.DataFrame(rows)

    df.index = pd.to_datetime(
        df.pop("Time"),
        unit="s",
        utc=True,
    )

    df = df[["Open", "High", "Low", "Close"]]
    df = df[~df.index.duplicated(keep="last")]
    df = df.sort_index()

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 800

    if limit > 0:
        df = df.tail(limit)

    if len(df) < 250:
        raise RuntimeError(
            f"Not enough candles for {code}: {len(df)}"
        )

    print(
        f"{code}: Yahoo Finance | "
        f"{symbol} | "
        f"{len(df)} candles | "
        f"Latest: {df.index[-1]}"
    )

    return df.astype(float)


class Overrides:
    """
    Temporarily set config values for one instrument.
    Restore everything after processing.
    """

    def __init__(self, name, values):
        self.name = name
        self.values = values

    def __enter__(self):

        self.old_cfg = {
            k: getattr(C, k, liq)
            for k in self.values
        }

        for k, v in self.values.items():
            setattr(C, k, v)

        self.old_sig = liq.msg_signal
        self.old_chart = liq.make_chart

        nm = self.name

        liq.msg_signal = (
            lambda s:
            self.old_sig(s).replace(
                "XAUUSD |",
                nm + " |",
                1,
            )
        )

        liq.make_chart = (
            lambda df, sig, path, title:
            self.old_chart(
                df,
                sig,
                path,
                title.replace("XAUUSD", nm),
            )
        )

        return self

    def __exit__(self, *args):

        liq.msg_signal = self.old_sig
        liq.make_chart = self.old_chart

        for k, old in self.old_cfg.items():

            if old is liq:
                delattr(C, k)
            else:
                setattr(C, k, old)


def run_one(
    key,
    now=None,
    fetch=None,
    tg_fn=None,
    workdir=".",
):

    p = PROFILES[key]

    with Overrides(p["name"], p["cfg"]):

        fx = fetch or (
            lambda:
            fetch_itick(
                p["code"],
                p["region"],
                p["cfg"]["LIQ_OUTPUTSIZE"],
            )
        )

        return liq.run(
            now=now,
            fetch=fx,
            tg_fn=tg_fn,
            workdir=workdir,
        )


def main(keys=None, **kw):

    for key in (keys or list(PROFILES)):

        err_path = f"error_{key}.json"

        try:

            run_one(key, **kw)

            if os.path.exists(err_path):
                os.remove(err_path)

        except Exception as e:

            err = {
                "time_utc": dt.datetime.now(
                    dt.timezone.utc
                ).isoformat(),

                "error": mask(repr(e)),

                "trace": mask(
                    traceback.format_exc()[-1500:]
                ),
            }

            liq.atomic_write(
                err_path,
                liq.dumps(err),
            )

            print(
                f"ERROR {key}:",
                err["error"],
            )

    return 0


if __name__ == "__main__":
    sys.exit(main())
