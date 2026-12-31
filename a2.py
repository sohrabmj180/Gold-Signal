"""
a2.py - setup A (EMA pullback) on the 5-MINUTE timeframe with the NEW trade management, for XAUUSD, US30, NAS100, BRENT and BTCUSD.   Run:  python a2.py
Env: TG_TOKEN, TG_CHAT_ID, TD_KEY (gold M5, Twelve Data). Index and Brent candles use FXEmpire/OANDA via liqx.py.
The rules of setup A are unchanged and still counted in CANDLES (EMA 20/50/200, pullback within 5 candles, cooldown 8 candles ...),
so on M5 every window is three times shorter in real time than it was on M15.
The ENTRY rules are exactly setup A (strategy.evaluate_at). What changed is the trade management:
  SL = 60 pips from the entry, TP1..TP4 = 60/120/180/240 pips   (1 pip = 0.10 $ for gold, 1 point for the indices).
  Messages: signal ("entry is active", chart + text) -> chart reply at each of TP1..TP4 -> full TP at TP4.
  A "stop hit" message is sent ONLY before TP1. After TP1 nothing is sent if price comes back to the entry (the signal just ends).
  No daily / weekly / monthly reports.  Files per instrument: a2_<key>_state.json / _log.csv / _signal.json."""
import os, sys, time, json, traceback, tempfile
import datetime as dt
import numpy as np
import pandas as pd
import config as C
import strategy as S
import engine as E
import liq, liqx

_MISSING = object()
DEFAULTS = {"A2_SL_PIPS": 60, "A2_TP_PIPS": 60, "A2_N_TP": 4, "A2_ACTIVE_MAX": 288, "A2_TF_MIN": 5, "A2_LATE_ATR": 0.3,
            "A2_EXPIRY_MESSAGE": True, "A2_M5_LIMIT": 1500}
def a2(name):
    return getattr(C, name, DEFAULTS[name])

PROFILES = {
    "gold": {"name": "XAUUSD", "index": None, "pip": 0.10, "cfg": {}},
    "us30": {"name": "US30", "index": ("US30", "GB"), "pip": 1.0, "cfg": {"SPREAD_USD": 1.0, "MIN_CANDLES": 250}},
    "nas100": {"name": "NAS100", "index": ("NAS100", "GB"), "pip": 1.0, "cfg": {"SPREAD_USD": 1.0, "MIN_CANDLES": 250}},
    "brent": {"name": "BRENT", "index": ("BRENT", None), "pip": 0.01, "cfg": {"SPREAD_USD": 0.03, "MIN_CANDLES": 250}},
    "btcusd": {"name": "BTCUSD", "index": ("BTCUSD", None), "pip": 10.0, "cfg": {"SPREAD_USD": 30.0, "MIN_CANDLES": 600}},
}
MSG_EXPIRE = "⏱ این سیگنال منقضی شد."
MSG_TP_A = {1: "🎯 تی‌پی اول تاچ شد ✅", 2: "🎯 تی‌پی دوم تاچ شد ✅", 3: "🎯 تی‌پی سوم تاچ شد ✅", 4: "🎯 فول تی‌پی شد ✅\n\nنوش جان همه شما عزیزان 🌹"}

# ------------------------------------------------------------------ data
def fetch_index(code, region):
    return liqx.fetch_market_data(code, region, a2("A2_M5_LIMIT"))        # 5-minute candles, used as they are

# ------------------------------------------------------------------ chart + caption
def make_chart_a(df, sig, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    d = df.iloc[-90:]
    n = len(d)
    bg, grid = "#0b1620", "#2a3a46"
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=130)
    fig.patch.set_facecolor(bg); ax.set_facecolor(bg)
    for x, (_, r) in enumerate(d.iterrows()):
        col = "#26a69a" if r["Close"] >= r["Open"] else "#ef5350"
        ax.vlines(x, r["Low"], r["High"], color=col, linewidth=1)
        ax.vlines(x, r["Open"], r["Close"], color=col, linewidth=3)
    x1 = n + 12
    ax.plot([0, x1], [sig["order"], sig["order"]], color="#4c8dff", linewidth=1.3)
    ax.text(x1, sig["order"], f" Entry {sig['order']:.2f}", color="#4c8dff", fontsize=7, va="bottom", ha="right")
    ax.plot([0, x1], [sig["sl"], sig["sl"]], color="#ef5350", linewidth=1.1, linestyle="--")
    ax.text(x1, sig["sl"], f" SL {sig['sl']:.2f}", color="#ef5350", fontsize=7, va="bottom", ha="right")
    for k, t in enumerate(sig["tps"], 1):
        hit = k <= sig["tp_hit"]
        ax.plot([0, x1], [t, t], color="#26a69a", linewidth=1.4 if hit else 0.8, linestyle="-" if hit else "--")
        ax.text(x1, t, f" TP{k} {t:.2f}" + (" ✔" if hit else ""), color="#26a69a", fontsize=7, va="bottom", ha="right")
    ys = [float(d["Low"].min()), float(d["High"].max()), sig["sl"], sig["order"]] + list(sig["tps"])
    pad = (max(ys) - min(ys)) * 0.06
    ax.set_ylim(min(ys) - pad, max(ys) + pad); ax.set_xlim(-1, x1 + 1)
    ax.set_title(title, fontsize=11, color="#c9d1d9", loc="left", fontweight="bold")
    ax.grid(color=grid, alpha=0.25, linewidth=0.5)
    for sp in ax.spines.values():
        sp.set_color(grid)
    ax.set_xticks([]); ax.yaxis.tick_right(); ax.tick_params(axis="y", colors="#c9d1d9", labelsize=7)
    fig.tight_layout(); fig.savefig(path, facecolor=bg); plt.close(fig)
    return path

def caption(s, name):
    lines = [f"{name} {C.SIDE_LABEL[s['side']]}", "✅ ورود فعال شد؛ وارد شوید", f"Entry: ≈ {s['order']:.2f}", f"SL: {s['sl']:.2f}"]
    lines += [f"TP{k + 1}: {t:.2f}" for k, t in enumerate(s["tps"])]
    return "\n".join(lines)

# ------------------------------------------------------------------ temporary settings
class Overrides:
    """Config values for ONE instrument + the liq module set up for M5 / 60-pip stop, TP 120 and 240. Everything is restored afterwards."""
    def __init__(self, key):
        p = PROFILES[key]
        self.name = p["name"]
        self.values = dict(p["cfg"], LIQ_TF_MIN=a2("A2_TF_MIN"), LIQ_PIP_USD=p["pip"], LIQ_ORDER_OFFSET_USD=0.0, LIQ_SL_PIPS=a2("A2_SL_PIPS"),
                           LIQ_TP_PIPS=a2("A2_TP_PIPS"), LIQ_N_TP=a2("A2_N_TP"), LIQ_ACTIVE_MAX=a2("A2_ACTIVE_MAX"),
                           LIQ_SILENT_AFTER_TP=1, LIQ_CANCEL_MESSAGE=False)
    def __enter__(self):
        self.old = {k: getattr(C, k, _MISSING) for k in self.values}
        for k, v in self.values.items():
            setattr(C, k, v)
        self.old_chart, self.old_tp, self.old_tf = liq.make_chart, liq.MSG_TP, S.TF
        liq.MSG_TP = MSG_TP_A
        S.TF = pd.Timedelta(minutes=a2("A2_TF_MIN"))                  # strategy.py counts candles of this length
        nm = self.name
        liq.make_chart = lambda df, sig, path, title: make_chart_a(df, sig, path, title.replace("XAUUSD", nm))
        return self
    def __exit__(self, *a):
        liq.make_chart, liq.MSG_TP, S.TF = self.old_chart, self.old_tp, self.old_tf
        for k, old in self.old.items():
            delattr(C, k) if old is _MISSING else setattr(C, k, old)

# ------------------------------------------------------------------ state
def new_state():
    st = liq.new_state()
    st["last_sig"] = {"BUY": None, "SELL": None}
    st["last_sl"] = {"BUY": None, "SELL": None}
    return st

def load_state(path):
    if not os.path.exists(path):
        return new_state()
    with open(path, encoding="utf-8") as f:
        st = json.load(f)
    base = new_state(); base.update({k: v for k, v in st.items() if k in base})
    return base

def _ctx(state):
    ts = lambda v: None if v is None else pd.Timestamp(v)
    return {"open": {s: any(x["side"] == s and x["status"] == "ACTIVE" for x in state["signals"].values()) for s in ("BUY", "SELL")},
            "last_signal_time": {k: ts(v) for k, v in state["last_sig"].items()},
            "last_sl_time": {k: ts(v) for k, v in state["last_sl"].items()}}

def advance(state, df, now, name):
    events, last = [], len(df) - 1
    lp = pd.Timestamp(state["last_processed"]) if state["last_processed"] else None
    idxs = [last] if lp is None else [int(i) for i in np.flatnonzero(df.index > lp)][-C.MAX_SCAN_CANDLES:]
    for i in idxs:
        ts, row = df.index[i], df.iloc[i]
        for s in list(state["signals"].values()):                          # 1) track the open signals on this candle
            if s["status"] != "ACTIVE":
                continue
            if ts >= E.market_close_after(pd.Timestamp(s["created"])):     # weekend / Friday close: the signal ends
                s["status"], s["close_time"] = "EXPIRED", ts.isoformat()
                evs = [{"type": "expire", "sid": s["id"]}] if s["tp_hit"] == 0 else []
            else:
                evs = liq.track(s, ts, float(row["High"]), float(row["Low"]))
                if s["status"] == "EXPIRED" and s["tp_hit"] == 0:
                    evs.append({"type": "expire", "sid": s["id"]})
                if s["status"] == "SL":
                    state["last_sl"][s["side"]] = (ts + S.TF).isoformat()
            events += evs
        res = S.evaluate_at(df, i, _ctx(state), None)                      # 2) look for a new setup-A signal
        if res["status"] != "SIGNAL":
            continue
        state["last_sig"][res["side"]] = res["time_utc"]                   # this touch candle is used, published or not
        fresh = (last - i) <= 1 and abs(float(df["Close"].iloc[-1]) - res["reference_price"]) <= a2("A2_LATE_ATR") * res["atr"]
        if not fresh:
            continue
        sid = state["next_id"]; state["next_id"] += 1
        sig = liq.build_signal(sid, res["side"], "A" + res["time_utc"], res["entry"], pd.Timestamp(res["time_utc"]))
        sig.update(status="ACTIVE", entry_time=ts.isoformat(), kind="market", setup="A")
        state["signals"][str(sid)] = sig
        events.append({"type": "signal", "sid": sid})
    state["last_processed"] = df.index[-1].isoformat()
    for e in events:                                                       # 3) turn events into queued messages
        s = state["signals"].get(str(e["sid"]))
        if s is None:
            continue
        if e["type"] == "signal":
            item = {"kind": "signal", "text": caption(s, name), "chart": True}
        elif e["type"] == "expire":
            if not a2("A2_EXPIRY_MESSAGE"):
                continue
            item = {"kind": "expire", "text": MSG_EXPIRE, "chart": False}
        else:
            before = len(state["outbox"]); liq.to_outbox(state, [e], now)
            if len(state["outbox"]) > before:
                state["outbox"][-1]["n"] = state["out_id"] - 1
            continue
        state["outbox"].append(dict(item, n=state["out_id"], sid=e["sid"], ts=now.isoformat()))
        state["out_id"] += 1
    return events

def payload(state, prep, now):
    sigs = [dict({k: s[k] for k in ("id", "side", "order", "sl", "tps", "level", "status", "tp_hit", "created", "entry_time")}, kind="market")
            for s in state["signals"].values() if s["status"] == "ACTIVE"]
    ok = prep["ok"]
    return {"generated_at": now.isoformat(), "market_open": bool(ok), "reason": None if ok else prep.get("reason"),
            "last_candle_utc": prep["df"].index[-1].isoformat() if ok else None,
            "price": round(float(prep["df"]["Close"].iloc[-1]), 2) if ok else None, "signals": sigs, "levels": {}}

def run_one(key, now=None, fetch=None, tg_fn=None, workdir="."):
    p = PROFILES[key]
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    if now.tzinfo is None:
        now = now.tz_localize("UTC")
    tg_fn = tg_fn or liq.tg
    j = lambda n: os.path.join(workdir, n)
    with Overrides(key):
        if fetch is None:
            fetch = (lambda: fetch_index(*p["index"])) if p["index"] else liq.fetch_m5
        sf, lf = j(f"a2_{key}_state.json"), j(f"a2_{key}_log.csv")
        state, rows = load_state(sf), liq.load_log(lf)
        prep = S.prepare(fetch(), now)
        if prep["ok"]:
            df = prep["df"]
            advance(state, df, now, p["name"])
            rows = liq.log_rows(rows, state)
            liq.write_if_changed(sf, liq.dumps(state))                      # save BEFORE sending: a crash cannot re-send
            liq.write_if_changed(lf, liq.log_text(rows))
            liq.deliver(state, df, tg_fn, now, os.path.join(tempfile.gettempdir(), f"a2_{key}.png"))
            for sid, s in list(state["signals"].items()):
                if s["status"] != "ACTIVE" and not any(it["sid"] == s["id"] for it in state["outbox"]):
                    del state["signals"][sid]
            liq.write_if_changed(sf, liq.dumps(state))
        out = payload(state, prep, now)
        liq.write_if_changed(j(f"a2_{key}_signal.json"), liq.dumps(out), normalize=liq._no_gen)
        return out

def main(keys=None, **kw):
    for key in (keys or list(PROFILES)):
        err_path = f"error_a2_{key}.json"
        try:
            run_one(key, **kw)
            if os.path.exists(err_path):
                os.remove(err_path)
        except Exception as e:                                             # one instrument failing never stops the others
            err = {"time_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "error": liqx.mask(repr(e)),
                   "trace": liqx.mask(traceback.format_exc()[-1500:])}
            liq.atomic_write(err_path, liq.dumps(err))
            print(f"ERROR {key}:", err["error"])
    return 0

if __name__ == "__main__":
    sys.exit(main())
