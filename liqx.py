"""
liqx.py - the same liquidity-sweep pending-order bot as liq.py (gold), for US30 (Dow Jones) and NAS100 (Nasdaq 100).
Data: iTick free plan (secret ITICK_KEY), 5-minute candles, region GB, codes US30 / NAS100.
Run after liq.py in the same workflow:  python liqx.py     Env: TG_TOKEN, TG_CHAT_ID, ITICK_KEY.
Gold is never touched: every setting below is applied only while one index is being processed, then restored.
Each index has its own files:  <key>_state.json, <key>_log.csv, <key>_signal.json (the website reads the last two)."""
import os, sys, json, traceback
import datetime as dt
import numpy as np
import pandas as pd
import requests
import config as C
import liq

HOST = "https://api-free.itick.org"
COMMON = {"LIQ_ORDER_OFFSET_USD": 0.0,     # the order sits exactly on the liquidity level
          "LIQ_PIP_USD": 1.0,              # 1 pip = 1 index point
          "LIQ_SL_PIPS": 70, "LIQ_TP_PIPS": 50, "LIQ_MIN_CANDLES": 120, "LIQ_OUTPUTSIZE": 800}
PROFILES = {
    "us30": {"name": "US30", "code": "US30", "region": "GB",
             "cfg": dict(COMMON, LIQ_MIN_DIST=40.0, LIQ_MAX_DIST=190.0, LIQ_STATE_FILE="us30_state.json",
                         LIQ_LOG_FILE="us30_log.csv", LIQ_SITE_FILE="us30_signal.json")},
    "nas100": {"name": "NAS100", "code": "NAS100", "region": "GB",
               "cfg": dict(COMMON, LIQ_MIN_DIST=20.0, LIQ_MAX_DIST=100.0, LIQ_STATE_FILE="nas100_state.json",
                           LIQ_LOG_FILE="nas100_log.csv", LIQ_SITE_FILE="nas100_signal.json")},
}

def mask(text):
    text = liq.mask(text)
    k = os.getenv("ITICK_KEY")
    return text.replace(k, "***") if k else text

def fetch_itick(code, region, limit, get=requests.get):
    key = os.getenv("ITICK_KEY")
    if not key:
        raise RuntimeError("ITICK_KEY is not set")
    try:
        r = get(f"{HOST}/indices/kline", params={"region": region, "code": code, "kType": 2, "limit": limit},
                headers={"accept": "application/json", "token": key}, timeout=20)
    except requests.RequestException as e:
        raise RuntimeError("iTick request failed: " + type(e).__name__) from None
    try:
        j = r.json()
    except ValueError:
        raise RuntimeError(f"iTick HTTP {r.status_code}, not JSON") from None
    if r.status_code != 200 or not isinstance(j, dict) or j.get("code") != 0:
        raise RuntimeError(mask(f"iTick error HTTP {r.status_code}: {json.dumps(j, ensure_ascii=False)[:200]}"))
    data = j.get("data")
    if not data:
        raise RuntimeError("iTick returned no candles")
    df = pd.DataFrame(data)
    for c in ("t", "o", "h", "l", "c"):
        if c not in df.columns:
            raise RuntimeError("iTick answer has no column " + c)
    t = df["t"].astype("int64")
    df.index = pd.to_datetime(t.where(t > 1e11, t * 1000), unit="ms", utc=True)        # bar OPEN time, UTC
    df = df.rename(columns={"o": "Open", "h": "High", "l": "Low", "c": "Close"})[["Open", "High", "Low", "Close"]]
    return df.astype(float).sort_index()

class Overrides:
    """Temporarily set config values / wrap liq functions for ONE instrument, then restore everything."""
    def __init__(self, name, values):
        self.name, self.values = name, values
    def __enter__(self):
        self.old_cfg = {k: getattr(C, k, liq) for k in self.values}                   # `liq` = "was not set"
        for k, v in self.values.items():
            setattr(C, k, v)
        self.old_sig, self.old_chart = liq.msg_signal, liq.make_chart
        nm = self.name
        liq.msg_signal = lambda s: self.old_sig(s).replace("XAUUSD |", nm + " |", 1)
        liq.make_chart = lambda df, sig, path, title: self.old_chart(df, sig, path, title.replace("XAUUSD", nm))
        return self
    def __exit__(self, *a):
        liq.msg_signal, liq.make_chart = self.old_sig, self.old_chart
        for k, old in self.old_cfg.items():
            if old is liq:
                delattr(C, k)
            else:
                setattr(C, k, old)

def run_one(key, now=None, fetch=None, tg_fn=None, workdir="."):
    p = PROFILES[key]
    with Overrides(p["name"], p["cfg"]):
        fx = fetch or (lambda: fetch_itick(p["code"], p["region"], p["cfg"]["LIQ_OUTPUTSIZE"]))
        return liq.run(now=now, fetch=fx, tg_fn=tg_fn, workdir=workdir)

def main(keys=None, **kw):
    for key in (keys or list(PROFILES)):
        err_path = f"error_{key}.json"
        try:
            run_one(key, **kw)
            if os.path.exists(err_path):
                os.remove(err_path)
        except Exception as e:                                   # one index failing never stops the other (or gold)
            err = {"time_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "error": mask(repr(e)),
                   "trace": mask(traceback.format_exc()[-1500:])}
            liq.atomic_write(err_path, liq.dumps(err))
            print(f"ERROR {key}:", err["error"])
    return 0

if __name__ == "__main__":
    sys.exit(main())
