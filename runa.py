"""
runa.py - setup A (EMA pullback, M15) for XAUUSD, US30 and NAS100.  Run in the workflow after liq.py and liqx.py:  python runa.py
Env: TG_TOKEN, TG_CHAT_ID, TD_KEY (gold M15 from Twelve Data), ITICK_KEY (indices: iTick M5 candles -> M15).
It reuses the existing setup-A code (strategy.py / engine.py / generate_signal.py) without editing it. While one instrument is
processed (and only then) these things change: name, spread, file names, only setup A is enabled, no "experimental" label and
no disclaimer line in the Telegram caption, and NO daily / weekly / monthly reports are sent.  Everything is restored afterwards.
Files: gold keeps signals_log.csv / state.json (its history); US30 -> a_us30_*, NAS100 -> a_nas100_*."""
import os, sys, time, json, traceback
import datetime as dt
import pandas as pd
import config as C
import strategy as S
import generate_signal as G
import liqx

M5_LIMIT = 1500                      # 5-minute candles requested from iTick (3 of them make one M15 candle)
_MISSING = object()
COMMON = {"ENABLE_SETUP_B": False, "ENABLE_SETUP_C": False}                   # only setup A
PROFILES = {
    "gold": {"index": None, "cfg": dict(COMMON, NAME="XAUUSD", SIGNAL_FILE="a_gold_signal.json", ERROR_FILE="error_a_gold.json")},
    "us30": {"index": ("US30", "GB"),
             "cfg": dict(COMMON, NAME="US30", SPREAD_USD=1.0, MIN_CANDLES=250, SIGNAL_FILE="a_us30_signal.json",
                         LOG_FILE="a_us30_log.csv", STATE_FILE="a_us30_state.json", ERROR_FILE="error_a_us30.json")},
    "nas100": {"index": ("NAS100", "GB"),
               "cfg": dict(COMMON, NAME="NAS100", SPREAD_USD=1.0, MIN_CANDLES=250, SIGNAL_FILE="a_nas100_signal.json",
                           LOG_FILE="a_nas100_log.csv", STATE_FILE="a_nas100_state.json", ERROR_FILE="error_a_nas100.json")},
}

def to_m15(m5):
    """5-minute candles -> 15-minute candles. A bucket is kept only when all three 5-minute candles exist."""
    g = m5.resample("15min")
    out = g.agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"})
    return out[g["Close"].count() == 3].dropna()

def fetch_index(code, region):
    return to_m15(liqx.fetch_itick(code, region, M5_LIMIT))

class Overrides:
    def __init__(self, values):
        self.values = values
    def __enter__(self):
        self.old = {k: getattr(C, k, _MISSING) for k in self.values}
        for k, v in self.values.items():
            setattr(C, k, v)
        self.saved = (S.effective_mode, G.make_caption, G.check_reports)
        orig_caption = G.make_caption
        def caption(sig, delay):                                   # same caption, without the disclaimer line
            lines = orig_caption(sig, delay).split("\n")
            if lines and lines[-1] == C.DISCLAIMER:
                lines = lines[:-1]
            return "\n".join(lines)
        S.effective_mode = lambda: "LIVE"                           # no "experimental" label (message prefix, chart title)
        G.make_caption = caption
        G.check_reports = lambda rows, state, now, tg_fn: False     # no daily / weekly / monthly reports
        return self
    def __exit__(self, *a):
        S.effective_mode, G.make_caption, G.check_reports = self.saved
        for k, old in self.old.items():
            if old is _MISSING:
                delattr(C, k)
            else:
                setattr(C, k, old)

def run_one(key, now=None, fetch=None, tg_fn=None, workdir=".", sleep_fn=time.sleep):
    p = PROFILES[key]
    with Overrides(p["cfg"]):
        if fetch is None and p["index"]:
            fetch = lambda: fetch_index(*p["index"])
        return G.run(now=now, fetch=fetch, tg_fn=tg_fn, workdir=workdir, sleep_fn=sleep_fn)

def main(keys=None, **kw):
    for key in (keys or list(PROFILES)):
        err_path = f"error_a_{key}.json"
        try:
            run_one(key, **kw)
            if os.path.exists(err_path):
                os.remove(err_path)
        except Exception as e:                                   # one instrument failing never stops the others
            err = {"time_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "error": liqx.mask(repr(e)),
                   "trace": liqx.mask(traceback.format_exc()[-1500:])}
            G.atomic_write(err_path, G.dumps(err))
            print(f"ERROR {key}:", err["error"])
    return 0

if __name__ == "__main__":
    sys.exit(main())
