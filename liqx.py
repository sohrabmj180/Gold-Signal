
"""
liqx.py - US30, NAS100 and Brent signal data.
US30/NAS100: Yahoo Finance, 5-minute candles.
BRENT: Biquote UKOIL OTC CFD, 5-minute candles (public API, no key).
iTick is disabled. Gold engine and configuration are not modified.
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

# Yahoo sources for the two US indices. Brent uses a separate CFD feed below.
YAHOO_SYMBOLS = {"US30": "YM=F", "NAS100": "NQ=F"}
YAHOO_ALTERNATES = {"US30": "^DJI", "NAS100": "^NDX"}
BIQUOTE_OHLC = "https://biquote.io/api/UKOIL/ohlc"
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

def _fetch_yahoo(code, limit, get=requests.get):
    errors = []
    symbols = list(dict.fromkeys([YAHOO_SYMBOLS[code], YAHOO_ALTERNATES[code]]))
    for symbol in symbols:
        try:
            encoded = requests.utils.quote(symbol, safe="")
            r = get(YAHOO_HOST + encoded, params={"range": "5d", "interval": "5m", "events": "history",
                     "includePrePost": "false"}, headers={"User-Agent": "Mozilla/5.0 (compatible; ZMAXGlobal/1.0)",
                     "Accept": "application/json"}, timeout=25)
            if r.status_code != 200:
                raise RuntimeError(f"Yahoo HTTP {r.status_code}")
            payload = r.json()
            chart = payload.get("chart", {})
            if chart.get("error") or not chart.get("result"):
                raise RuntimeError("Yahoo returned no result")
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
            df = _valid_frame(rows, code, limit)
            print(f"{code}: Yahoo {symbol} | {len(df)} candles | Latest: {df.index[-1]}")
            return df
        except Exception as e:
            errors.append(f"{symbol}: {type(e).__name__} - {str(e)[:100]}")
    raise RuntimeError("Yahoo sources failed; " + " | ".join(errors))


def _fetch_biquote_brent(limit, get=requests.get):
    """Fetch closed 5-minute UKOIL CFD candles from Biquote's public API."""
    try:
        r = get(
            BIQUOTE_OHLC,
            params={"interval": "5m", "limit": 1000},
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
    if str(payload.get("interval", "")).lower() != "5m":
        raise RuntimeError("Biquote returned an unexpected timeframe")

    rows = []
    for bar in payload.get("bars") or []:
        # Never feed a still-forming candle into the strategy.
        if bar.get("isOpen") is True:
            continue
        try:
            ts = pd.Timestamp(bar["openTime"])
            ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
            o, h, l, close = (float(bar[k]) for k in ("open", "high", "low", "close"))
            if not all(np.isfinite(v) and v > 0 for v in (o, h, l, close)):
                continue
            rows.append({"Time": ts.timestamp(), "Open": o, "High": h, "Low": l, "Close": close})
        except (KeyError, TypeError, ValueError, OverflowError):
            continue

    df = _valid_frame(rows, "BRENT", limit)
    last_closed_at = df.index[-1] + pd.Timedelta(minutes=5)
    lag_minutes = (pd.Timestamp.now(tz="UTC") - last_closed_at).total_seconds() / 60
    if lag_minutes > 20:
        raise RuntimeError(f"Biquote UKOIL feed is stale: last closed candle {df.index[-1]} UTC ({lag_minutes:.1f} min lag)")

    print(f"BRENT: Biquote UKOIL CFD | {len(df)} closed M5 candles | Latest: {df.index[-1]} | lag: {lag_minutes:.1f} min")
    return df


def fetch_market_data(code, region=None, limit=800, get=requests.get):
    """Yahoo for US indices; Biquote UKOIL CFD for Brent. No iTick requests or keys."""
    code = str(code).upper().strip()
    if code == "BRENT":
        return _fetch_biquote_brent(limit, get=get)
    if code not in YAHOO_SYMBOLS:
        raise RuntimeError("Unsupported instrument: " + code)
    return _fetch_yahoo(code, limit, get=get)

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
    },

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
            fetch_market_data(
                p["code"],
                p["region"],
                p["cfg"]["LIQ_OUTPUTSIZE"],
            )
        )

        # Brent uses a third-party OTC CFD feed. Keep calculations and site data
        # running, but suppress Telegram publication until its price basis is
        # compared with the owner's Trendo quote.
        delivery = tg_fn
        if key == "brent" and tg_fn is None:
            def delivery(method, data=None, files=None):
                msg = (data or {}).get("text") or (data or {}).get("caption") or ""
                print(f"BRENT SHADOW (not sent to Telegram): {str(msg)[:240]}")
                return {"message_id": -1}

        return liq.run(
            now=now,
            fetch=fx,
            tg_fn=delivery,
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
