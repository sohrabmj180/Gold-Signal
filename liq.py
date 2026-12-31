"""
Setup L - liquidity sweep pending orders on M5 (XAUUSD).  GitHub Actions entry point:  python liq.py
Env: TG_TOKEN, TG_CHAT_ID, TD_KEY.   State: liq_state.json, log: liq_log.csv, website data: signal.json.

Idea: swing highs / swing lows that nobody has touched yet hold stop-loss liquidity. The bot marks them and, BEFORE price
gets there, publishes a pending order just beyond the level (price usually spikes through it and reverses):
  level = swing HIGH  -> Sell Limit  order = high + 2 $   SL = order + 50 pips   TP1..TP4 = order - 50/100/150/200 pips
  level = swing LOW   -> Buy Limit   order = low  - 2 $   SL = order - 50 pips   TP1..TP4 = order + 50/100/150/200 pips
(1 pip = 0.10 $ for gold.)  Every number below can be changed in config.py (names LIQ_*); defaults live in DEFAULTS.
Messages: signal (text only) -> reply "entry active" -> reply with chart for each TP -> SL message only BEFORE TP1.
After TP1 nothing is sent if price comes back to the entry / SL (the signal just ends)."""
import os, io, re, csv, json, math, time, tempfile, traceback
import datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import requests
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import config as C
import strategy as S
import fib as F

TEHRAN = ZoneInfo("Asia/Tehran")
DEFAULTS = {
    "LIQ_TF_MIN": 5, "LIQ_OUTPUTSIZE": 1500, "LIQ_MIN_CANDLES": 300,
    "LIQ_PIVOT_L": 6,            # swing = higher/lower than 6 candles (30 min) on each side
    "LIQ_LOOKBACK": 288,         # 24 hours of M5 searched for levels
    "LIQ_SIG_BACK": 48,          # a level must be the extreme of the 48 candles (4 h) before it
    "LIQ_PIP_USD": 0.10, "LIQ_ORDER_OFFSET_USD": 2.0, "LIQ_SL_PIPS": 50, "LIQ_TP_PIPS": 50, "LIQ_N_TP": 4,
    "LIQ_MIN_DIST": 3.0, "LIQ_MAX_DIST": 15.0,   # order must be 3..15 $ away from the current price (signal comes BEFORE price arrives)
    "LIQ_PENDING_MAX": 72,       # an order that is not filled within 72 candles (6 h) is cancelled
    "LIQ_ACTIVE_MAX": 864,       # a live signal is dropped silently after 3 days
    "LIQ_MAX_PER_DAY": 4,        # at most 4 new signals per Tehran day (protects the channel from spam)
    "LIQ_WINDOW": (("Asia/Tehran", "05:00", "23:00"),),   # new signals only inside this window; tracking never stops
    "LIQ_MAX_LAG": 3,            # last closed candle older than 3 candles -> market closed, no new signals
    "LIQ_CANCEL_MESSAGE": True,
    "LIQ_SILENT_AFTER_TP": 1,    # once this many TPs were touched, a return to the entry / SL ends the signal silently
    "LIQ_STATE_FILE": "liq_state.json", "LIQ_LOG_FILE": "liq_log.csv", "LIQ_SITE_FILE": "signal.json",
}
def cfg(name):
    return getattr(C, name, DEFAULTS[name])

def TF():
    return pd.Timedelta(minutes=cfg("LIQ_TF_MIN"))

LOG_COLUMNS = ["id", "created_utc", "side", "level", "order", "sl", "tp1", "tp2", "tp3", "tp4", "status", "tp_hit",
               "entry_time_utc", "close_time_utc"]

# ------------------------------------------------------------------ messages (edit the wording here)
def _p(x):
    return f"{x:.2f}"

def msg_signal(s):
    kind = "Sell Limit" if s["side"] == "SELL" else "Buy Limit"
    lvl = "سقف" if s["side"] == "SELL" else "کف"
    lines = [f"XAUUSD | {kind} 📍", f"Order: {_p(s['order'])}", f"SL: {_p(s['sl'])}"]
    lines += [f"TP{k + 1}: {_p(t)}" for k, t in enumerate(s["tps"])]
    lines.append(f"نقدینگی {lvl}: {_p(s['level'])}")
    return "\n".join(lines)

MSG_ENTRY = "ورود فعال شد ✅"
MSG_SL = "حد ضرر فعال شد ❌"
MSG_CANCEL = "❌ این اردر لغو شد (قیمت به اردر نرسید)."
MSG_TP = {1: "تی‌پی اول ✅", 2: "تی‌پی دوم ✅\n\n⚠️ ریسک‌فری اختیاری: می‌تونید نصف حجم رو ببندید و ریسک‌فری کنید.",
          3: "تی‌پی سوم ✅", 4: "🎯 فول تی‌پی شد ✅\n\nنوش جان همه شما عزیزان 🌹"}

# ------------------------------------------------------------------ levels and signal creation
def in_window(close_ts):
    u = close_ts.tz_convert("UTC")
    if u.weekday() >= 5:
        return False
    if u.weekday() == 4 and u.time() > S._t(C.FRIDAY_CUTOFF_UTC):
        return False
    for tzname, a, b in cfg("LIQ_WINDOW"):
        if S._t(a) <= close_ts.tz_convert(ZoneInfo(tzname)).time() < S._t(b):
            return True
    return False

def find_levels(df, i):
    """Latest UNSWEPT swing high and swing low that are the extreme of the LIQ_SIG_BACK candles before them.
    Returns {"H": (id, price) | None, "L": (id, price) | None}.  A swing needs LIQ_PIVOT_L candles to its right (no look-ahead)."""
    w = df.iloc[max(0, i - cfg("LIQ_LOOKBACK") + 1): i + 1]
    Hh, Ll = w["High"].values, w["Low"].values
    out = {"H": None, "L": None}
    for k, t, p in F.swing_pivots(w, cfg("LIQ_PIVOT_L")):
        a = max(0, k - cfg("LIQ_SIG_BACK"))
        if t == "H":
            if (k == 0 or p >= Hh[a:k].max()) and (k + 1 >= len(w) or Hh[k + 1:].max() < p):
                out["H"] = ("H" + w.index[k].strftime("%Y%m%d%H%M"), p)
        else:
            if (k == 0 or p <= Ll[a:k].min()) and (k + 1 >= len(w) or Ll[k + 1:].min() > p):
                out["L"] = ("L" + w.index[k].strftime("%Y%m%d%H%M"), p)
    return out

def new_state():
    return {"version": 1, "last_processed": None, "next_id": 1, "signals": {}, "used": [], "day": {"date": "", "n": 0},
            "outbox": [], "out_id": 1}

def build_signal(sid, side, level_id, level, created):
    off, pip = cfg("LIQ_ORDER_OFFSET_USD"), cfg("LIQ_PIP_USD")
    sgn = 1 if side == "SELL" else -1                   # SELL: everything above/below flipped relative to BUY
    order = level + sgn * off
    sl = order + sgn * cfg("LIQ_SL_PIPS") * pip
    tps = [order - sgn * cfg("LIQ_TP_PIPS") * pip * (k + 1) for k in range(cfg("LIQ_N_TP"))]
    return {"id": sid, "side": side, "level_id": level_id, "level": round(level, 2), "order": round(order, 2),
            "sl": round(sl, 2), "tps": [round(t, 2) for t in tps], "created": created.isoformat(), "status": "PENDING",
            "tp_hit": 0, "entry_time": None, "close_time": None, "msg_id": None, "age": 0}

def maybe_create(state, df, i, now):
    """Creates new pending-order signals from the LAST closed candle only (a signal must be fresh)."""
    close_ts = df.index[i] + TF()
    if not in_window(close_ts):
        return []
    if (now - close_ts) > cfg("LIQ_MAX_LAG") * TF():
        return []
    today = close_ts.tz_convert(TEHRAN).date().isoformat()
    if state["day"]["date"] != today:
        state["day"] = {"date": today, "n": 0}
    lv, close, events = find_levels(df, i), float(df["Close"].iloc[i]), []
    for side, key in (("SELL", "H"), ("BUY", "L")):
        if lv[key] is None or state["day"]["n"] >= cfg("LIQ_MAX_PER_DAY"):
            continue
        lid, price = lv[key]
        if lid in state["used"] or any(s["side"] == side and s["status"] in ("PENDING", "ACTIVE") for s in state["signals"].values()):
            continue
        order = price + cfg("LIQ_ORDER_OFFSET_USD") if side == "SELL" else price - cfg("LIQ_ORDER_OFFSET_USD")
        dist = order - close if side == "SELL" else close - order
        if not (cfg("LIQ_MIN_DIST") <= dist <= cfg("LIQ_MAX_DIST")):
            continue
        sid = state["next_id"]; state["next_id"] += 1
        sig = build_signal(sid, side, lid, price, close_ts)
        state["signals"][str(sid)] = sig
        state["used"] = (state["used"] + [lid])[-300:]
        state["day"]["n"] += 1
        events.append({"type": "signal", "sid": sid})
    return events

# ------------------------------------------------------------------ tracking (one closed candle at a time)
def track(sig, c_open, high, low):
    """Advance one signal by one closed candle. Returns events [{"type": entry|tp|sl|cancel, "k": n, "sid": id}].
    Conservative rules: a candle that touches SL and a TP counts as SL; targets are not credited in the candle that
    filled the order; after TP1 (LIQ_SILENT_AFTER_TP) a return to the entry only ends the signal (silently)."""
    ev, sid = [], sig["id"]
    if sig["status"] in ("CLOSED", "CANCELLED", "SL", "TP4", "ENDED", "EXPIRED"):
        return ev
    if c_open < pd.Timestamp(sig["created"]):
        return ev
    sgn = 1 if sig["side"] == "SELL" else -1
    h, l = (high, low) if sgn == 1 else (-low, -high)          # work in the SELL frame
    order, sl, tps = sgn * sig["order"], sgn * sig["sl"], [sgn * t for t in sig["tps"]]
    sig["age"] += 1
    if sig["status"] == "PENDING":
        if h >= order:
            sig["status"], sig["entry_time"] = "ACTIVE", c_open.isoformat()
            ev.append({"type": "entry", "sid": sid})
            if h >= sl:                                         # spike through entry AND stop in one candle
                sig["status"], sig["close_time"] = "SL", c_open.isoformat()
                ev.append({"type": "sl", "sid": sid})
        elif sig["age"] >= cfg("LIQ_PENDING_MAX"):
            sig["status"], sig["close_time"] = "CANCELLED", c_open.isoformat()
            ev.append({"type": "cancel", "sid": sid})
        return ev
    # ACTIVE
    if sig["entry_time"] == c_open.isoformat():
        return ev
    if sig["tp_hit"] >= cfg("LIQ_SILENT_AFTER_TP"):
        if h >= order:                                           # back at the entry: nothing is announced
            sig["status"], sig["close_time"] = "ENDED", c_open.isoformat()
            return ev
    elif h >= sl and l > tps[0]:
        # Before TP1, SL is announced only if TP1 was not touched on this candle.
        sig["status"], sig["close_time"] = "SL", c_open.isoformat()
        ev.append({"type": "sl", "sid": sid})
        return ev
    while sig["tp_hit"] < len(tps) and l <= tps[sig["tp_hit"]]:
        sig["tp_hit"] += 1
        ev.append({"type": "tp", "k": sig["tp_hit"], "sid": sid})
    if sig["tp_hit"] == len(tps):
        sig["status"], sig["close_time"] = "TP4", c_open.isoformat()
    elif sig["age"] >= cfg("LIQ_ACTIVE_MAX"):
        sig["status"], sig["close_time"] = "EXPIRED", c_open.isoformat()
    return ev

def to_outbox(state, events, now):
    for e in events:
        s = state["signals"].get(str(e["sid"]))
        if s is None:
            continue
        if e["type"] == "signal":
            kind, text, chart = "signal", msg_signal(s), False
        elif e["type"] == "entry":
            kind, text, chart = "entry", MSG_ENTRY, False
        elif e["type"] == "sl":
            kind, text, chart = "sl", MSG_SL, False
        elif e["type"] == "cancel":
            if not cfg("LIQ_CANCEL_MESSAGE"):
                continue
            kind, text, chart = "cancel", MSG_CANCEL, False
        else:
            kind, text, chart = f"tp{e['k']}", MSG_TP[e["k"]], True
        state["outbox"].append({"n": state["out_id"], "sid": e["sid"], "kind": kind, "text": text, "chart": chart,
                                "ts": now.isoformat()})
        state["out_id"] += 1
def advance(state, df, now):
    """Process every closed candle since last time, then look for new levels on the last candle."""
    events = []
    lp = pd.Timestamp(state["last_processed"]) if state["last_processed"] else None
    if lp is None:
        state["last_processed"] = df.index[-1].isoformat()          # first run: nothing to replay
    else:
        for ts in df.index[df.index > lp][-400:]:
            row = df.loc[ts]
            for s in list(state["signals"].values()):
                events += track(s, ts, float(row["High"]), float(row["Low"]))
        state["last_processed"] = df.index[-1].isoformat()
    events += maybe_create(state, df, len(df) - 1, now)
    to_outbox(state, events, now)
    return events

# ------------------------------------------------------------------ chart
def make_chart(df, sig, path, title):
    from matplotlib.patches import Rectangle
    n_show = 90
    d = df.iloc[-n_show:]
    n = len(d)
    bg, grid = "#0b1620", "#2a3a46"
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=130)
    fig.patch.set_facecolor(bg); ax.set_facecolor(bg)
    for x, (_, r) in enumerate(d.iterrows()):
        col = "#26a69a" if r["Close"] >= r["Open"] else "#ef5350"
        ax.vlines(x, r["Low"], r["High"], color=col, linewidth=1)
        ax.vlines(x, r["Open"], r["Close"], color=col, linewidth=3)
    x1 = n + 12
    ax.axhline(sig["level"], color="#f0b90b", linestyle=":", linewidth=0.9)
    ax.text(0, sig["level"], " liquidity", color="#f0b90b", fontsize=7, va="bottom")
    ax.plot([0, x1], [sig["order"], sig["order"]], color="#4c8dff", linewidth=1.3)
    ax.text(x1, sig["order"], f" Entry {_p(sig['order'])}", color="#4c8dff", fontsize=7, va="bottom", ha="right")
    ax.plot([0, x1], [sig["sl"], sig["sl"]], color="#ef5350", linewidth=1.1, linestyle="--")
    ax.text(x1, sig["sl"], f" SL {_p(sig['sl'])}", color="#ef5350", fontsize=7, va="bottom", ha="right")
    for k, t in enumerate(sig["tps"], 1):
        hit = k <= sig["tp_hit"]
        ax.plot([0, x1], [t, t], color="#26a69a", linewidth=1.4 if hit else 0.8, linestyle="-" if hit else "--")
        ax.text(x1, t, f" TP{k} {_p(t)}" + (" ✔" if hit else ""), color="#26a69a", fontsize=7, va="bottom", ha="right")
    ys = [float(d["Low"].min()), float(d["High"].max()), sig["sl"], sig["order"], sig["level"]] + list(sig["tps"])
    pad = (max(ys) - min(ys)) * 0.06
    ax.set_ylim(min(ys) - pad, max(ys) + pad); ax.set_xlim(-1, x1 + 1)
    ax.set_title(title, fontsize=11, color="#c9d1d9", loc="left", fontweight="bold")
    ax.grid(color=grid, alpha=0.25, linewidth=0.5)
    for sp in ax.spines.values():
        sp.set_color(grid)
    ax.set_xticks([]); ax.yaxis.tick_right(); ax.tick_params(axis="y", colors="#c9d1d9", labelsize=7)
    fig.tight_layout(); fig.savefig(path, facecolor=bg); plt.close(fig)
    return path

# ------------------------------------------------------------------ telegram / io helpers
def mask(text):
    text = str(text)
    for var in ("TG_TOKEN", "TD_KEY"):
        v = os.getenv(var)
        if v:
            text = text.replace(v, "***")
    return re.sub(r"bot\d+:[A-Za-z0-9_-]+", "bot***", text)

def tg(method, data=None, files=None):
    tok, chat = os.getenv("TG_TOKEN"), os.getenv("TG_CHAT_ID")
    if not (tok and chat):
        print("Telegram not configured")
        return None
    data = dict(data or {}); data["chat_id"] = chat
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/{method}", data=data, files=files, timeout=30)
        j = r.json()
        if not j.get("ok"):
            print("Telegram error:", mask(j))
            return None
        return j.get("result") or {}
    except Exception as e:
        print("Telegram exception:", mask(e))
        return None

def deliver(state, df, tg_fn, now, chart_path):
    """Send queued messages in order. A failed message stays queued (retried next run); old ones are dropped."""
    keep, blocked = [], set()
    for it in state["outbox"]:
        if (now - pd.Timestamp(it["ts"])) > pd.Timedelta(hours=6):
            continue                                                      # too old to be useful
        s = state["signals"].get(str(it["sid"]))
        if s is None or it["sid"] in blocked:
            if s is not None:
                keep.append(it)
            continue
        data = {"text": it["text"]}
        if it["kind"] != "signal":
            if s["msg_id"] is None:                                        # the signal itself was never delivered
                keep.append(it); blocked.add(it["sid"]); continue
            data["reply_to_message_id"] = s["msg_id"]
        res = None
        for _ in range(3):
            if it["chart"]:
                path = make_chart(df, s, chart_path, f"XAUUSD {s['side']} | " + ("FULL TP" if it["kind"] == "tp4" else it["kind"].upper()))
                with open(path, "rb") as f:
                    res = tg_fn("sendPhoto", {"caption": it["text"], **({"reply_to_message_id": data["reply_to_message_id"]} if "reply_to_message_id" in data else {})}, {"photo": f})
            else:
                res = tg_fn("sendMessage", data)
            if res is not None:
                break
        if res is None:
            keep.append(it); blocked.add(it["sid"])
            continue
        if it["kind"] == "signal":
            s["msg_id"] = res.get("message_id")
    state["outbox"] = keep

def atomic_write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)

def write_if_changed(path, text, normalize=None):
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
        if old == text or (normalize and normalize(old) == normalize(text)):
            return False
    except FileNotFoundError:
        pass
    atomic_write(path, text)
    return True

def dumps(o):
    def clean(x):
        if isinstance(x, (float, np.floating)):
            return float(x) if math.isfinite(float(x)) else None
        if isinstance(x, np.integer):
            return int(x)
        if isinstance(x, np.bool_):
            return bool(x)
        if isinstance(x, dict):
            return {str(k): clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [clean(v) for v in x]
        return x
    return json.dumps(clean(o), ensure_ascii=False, allow_nan=False, indent=1)

def _no_gen(text):
    try:
        d = json.loads(text); d.pop("generated_at", None); return d
    except Exception:
        return text

def load_state(path):
    if not os.path.exists(path):
        return new_state()
    with open(path, encoding="utf-8") as f:
        st = json.load(f)
    base = new_state(); base.update({k: v for k, v in st.items() if k in base})
    return base

def load_log(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def log_rows(rows, state):
    byid = {str(r["id"]): r for r in rows}
    for s in state["signals"].values():
        row = {"id": s["id"], "created_utc": s["created"], "side": s["side"], "level": s["level"], "order": s["order"],
               "sl": s["sl"], "status": s["status"], "tp_hit": s["tp_hit"], "entry_time_utc": s["entry_time"],
               "close_time_utc": s["close_time"], **{f"tp{k + 1}": t for k, t in enumerate(s["tps"])}}
        if str(s["id"]) in byid:
            byid[str(s["id"])].update(row)
        else:
            byid[str(s["id"])] = row; rows.append(row)
    return rows

def log_text(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=LOG_COLUMNS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in LOG_COLUMNS})
    return buf.getvalue()

def fetch_m5():
    key = os.getenv("TD_KEY")
    if not key:
        raise RuntimeError("TD_KEY is not set")
    params = {"symbol": getattr(C, "TD_SYMBOL", "XAU/USD"), "interval": f"{cfg('LIQ_TF_MIN')}min",
              "outputsize": cfg("LIQ_OUTPUTSIZE"), "timezone": "UTC", "apikey": key}
    try:
        r = requests.get("https://api.twelvedata.com/time_series", params=params, timeout=20)
    except requests.RequestException as e:
        raise RuntimeError("TwelveData request failed: " + type(e).__name__) from None
    if r.status_code != 200:
        raise RuntimeError(f"TwelveData HTTP {r.status_code}")
    try:
        payload = r.json()
    except ValueError:
        raise RuntimeError("TwelveData returned non-JSON") from None
    try:
        return S.parse_twelvedata(payload)
    except RuntimeError as e:
        raise RuntimeError(S._scrub(e, key)) from None

def clean_candles(raw, now):
    df = raw[["Open", "High", "Low", "Close"]].astype(float).replace([np.inf, -np.inf], np.nan).dropna()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df.index = df.index.tz_convert("UTC")
    return df[df.index + TF() <= now]

def site_payload(state, df, now):
    last_close = df.index[-1] + TF() if len(df) else None
    market_open = last_close is not None and (now - last_close) <= cfg("LIQ_MAX_LAG") * TF()
    live = [{k: s[k] for k in ("id", "side", "order", "sl", "tps", "level", "status", "tp_hit", "created", "entry_time")}
            for s in state["signals"].values() if s["status"] in ("PENDING", "ACTIVE")]
    lv = find_levels(df, len(df) - 1) if len(df) > 2 * cfg("LIQ_PIVOT_L") + 1 else {"H": None, "L": None}
    return {"generated_at": now.isoformat(), "market_open": bool(market_open),
            "last_candle_utc": None if last_close is None else (last_close - TF()).isoformat(),
            "price": None if not len(df) else round(float(df["Close"].iloc[-1]), 2),
            "signals": live, "levels": {"high": None if lv["H"] is None else round(lv["H"][1], 2),
                                        "low": None if lv["L"] is None else round(lv["L"][1], 2)},
            "pip_usd": cfg("LIQ_PIP_USD")}

def run(now=None, fetch=None, tg_fn=None, workdir="."):
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    if now.tzinfo is None:
        now = now.tz_localize("UTC")
    fetch, tg_fn = fetch or fetch_m5, tg_fn or tg
    j = lambda n: os.path.join(workdir, n)
    state = load_state(j(cfg("LIQ_STATE_FILE")))
    rows = load_log(j(cfg("LIQ_LOG_FILE")))
    df = clean_candles(fetch(), now)
    if len(df) < cfg("LIQ_MIN_CANDLES"):
        raise RuntimeError(f"only {len(df)} candles received")
    advance(state, df, now)
    rows = log_rows(rows, state)
    write_if_changed(j(cfg("LIQ_STATE_FILE")), dumps(state))             # save BEFORE sending: a crash cannot re-send
    write_if_changed(j(cfg("LIQ_LOG_FILE")), log_text(rows))
    deliver(state, df, tg_fn, now, os.path.join(tempfile.gettempdir(), "liq_chart.png"))
    for sid, s in list(state["signals"].items()):                        # forget finished signals once their messages are out
        if s["status"] not in ("PENDING", "ACTIVE") and not any(it["sid"] == s["id"] for it in state["outbox"]):
            del state["signals"][sid]
    write_if_changed(j(cfg("LIQ_STATE_FILE")), dumps(state))
    payload = site_payload(state, df, now)
    write_if_changed(j(cfg("LIQ_SITE_FILE")), dumps(payload), normalize=_no_gen)
    return payload

def main():
    err_path = "error.json"
    try:
        run()
        if os.path.exists(err_path):
            os.remove(err_path)
    except Exception as e:
        err = {"time_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "error": mask(repr(e)),
               "trace": mask(traceback.format_exc()[-1500:])}
        atomic_write(err_path, dumps(err))
        print("ERROR:", err["error"])

if __name__ == "__main__":
    main()
