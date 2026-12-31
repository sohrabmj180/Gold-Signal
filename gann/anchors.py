"""Gann anchors (pure functions on CLOSED candles; no look-ahead).
  * confirmation of an extreme with four closes:  high: C1 > C2 > C3 > C4 > C5   low: C1 < C2 < C3 < C4 < C5
    (C1 = the candle that formed the extreme, C2..C5 = the four closed candles after it; the anchor PRICE is that candle's real High / Low)
  * 4H break: two consecutive 4H candles CLOSING outside the high or the low (wicks are ignored)
  * selection of a range (EXPERIMENTAL rule, only for shadow / backtest) and the owner's MANUAL anchors
  * state: anchors stay valid until a 4H break; then everything depending on them is dropped at once (NO_TRADE)."""
import copy
import pandas as pd
from . import config as K

H1, H4 = pd.Timedelta(hours=1), pd.Timedelta(hours=4)

def closed(df, now, step):
    return df[df.index + step <= pd.Timestamp(now)]

def atr(df, n):
    pc = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()

def confirmed_pivots(h1, now, kind):
    """Confirmed extremes of 1H candles (index = candle open time, UTC). Uses only candles closed at `now`."""
    d = closed(h1, now, H1)
    n, left = K.get("CONFIRM_CLOSES"), K.get("PIVOT_LEFT")
    hi, lo, cl = d["High"].values, d["Low"].values, d["Close"].values
    out = []
    for i in range(max(left, len(d) - K.get("LOOKBACK_H1")), len(d) - n):
        if kind == "high":
            ext = hi[i] >= hi[i - left:i].max() and hi[i] > hi[i + 1:i + 1 + n].max()
            chain = all(cl[i + k] > cl[i + k + 1] for k in range(n))             # C1 > C2 > ... > C(n+1), strictly
            price = hi[i]
        else:
            ext = lo[i] <= lo[i - left:i].min() and lo[i] < lo[i + 1:i + 1 + n].min()
            chain = all(cl[i + k] < cl[i + k + 1] for k in range(n))
            price = lo[i]
        if ext and chain:
            out.append({"kind": kind, "time": d.index[i], "price": float(price), "confirmed_at": d.index[i + n] + H1})
    return out

def h4_from_h1(h1, now, offset_hours=None):
    """4H candles built from 1H candles: only COMPLETE and closed 4H candles. Bins start at offset, offset+4h, ... (UTC)."""
    off = K.get("H4_OFFSET_HOURS") if offset_hours is None else offset_hours
    g = h1.resample("4h", offset=f"{off}h")
    out = g.agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"})
    out = out[g["Close"].count() == 4].dropna()
    return closed(out, now, H4)

def first_break(h4, high, low, after, now):
    """Two consecutive 4H candles CLOSING beyond an anchor price. Only candles opened at/after `after` and closed at `now` count."""
    need, up, dn = K.get("BREAK_CLOSES"), 0, 0
    d = closed(h4, now, H4)
    for ts, row in d[d.index >= pd.Timestamp(after)].iterrows():
        c = row["Close"]
        up = up + 1 if c > high else 0
        dn = dn + 1 if c < low else 0
        if up >= need:
            return {"side": "high", "time": ts + H4}
        if dn >= need:
            return {"side": "low", "time": ts + H4}
    return None

def _pack(hp, lp, mode):
    return {"mode": mode, "high": {"price": hp["price"], "time": pd.Timestamp(hp["time"]).isoformat()},
            "low": {"price": lp["price"], "time": pd.Timestamp(lp["time"]).isoformat()}}

def select_anchors(h1, now, h4=None):
    """EXPERIMENTAL selection: among confirmed highs/lows, the pair with the LARGEST range such that the range is big (>= MIN_RANGE_ATR x 1H ATR,
    measured with data known at the confirmation), the last close is inside it, no 1H close was outside it since the older anchor
    (STRICT_INSIDE) and no 4H break happened. Not a confirmed rule of the owner."""
    d = closed(h1, now, H1)
    highs, lows = confirmed_pivots(h1, now, "high"), confirmed_pivots(h1, now, "low")
    if d.empty or not highs or not lows:
        return None
    a, last, best = atr(d, K.get("ATR_N")), float(d["Close"].iloc[-1]), None
    for hp in highs:
        for lp in lows:
            R = hp["price"] - lp["price"]
            if R <= 0 or hp["time"] == lp["time"]:
                continue
            older, newer = min(hp["time"], lp["time"]), max(hp["time"], lp["time"])
            conf = max(hp["confirmed_at"], lp["confirmed_at"])
            av = a[a.index < conf].dropna()
            if av.empty or R < K.get("MIN_RANGE_ATR") * float(av.iloc[-1]):
                continue
            if not lp["price"] <= last <= hp["price"]:
                continue
            if K.get("STRICT_INSIDE") and not d.loc[older:, "Close"].between(lp["price"], hp["price"]).all():
                continue
            if h4 is not None and first_break(h4, hp["price"], lp["price"], newer, now):
                continue
            key = (R, newer)
            if best is None or key > best[0]:
                best = (key, hp, lp)
    return None if best is None else _pack(best[1], best[2], "auto")

def manual_anchors():
    m = K.get("MANUAL_ANCHORS")
    if not m:
        return None
    hp, lp = m["high"], m["low"]
    if not (float(hp["price"]) > float(lp["price"])) or pd.Timestamp(hp["time"]).tzinfo is None or pd.Timestamp(lp["time"]).tzinfo is None:
        raise ValueError("manual anchors need high > low and timezone-aware times")
    return _pack({"price": float(hp["price"]), "time": hp["time"]}, {"price": float(lp["price"]), "time": lp["time"]}, "manual")

def fan_from_anchors(a):
    from .geometry import DualFan
    return DualFan(a["low"]["price"], a["low"]["time"], a["high"]["price"], a["high"]["time"])

def new_state():
    return {"status": "NO_TRADE", "reason": "NO_ANCHORS", "anchors": None, "created_at": None, "history": []}

def update_state(state, h1, now, h4=None):
    """Returns a NEW state.  VALID anchors are kept until a 4H break; on a break the old anchors (and so every level and fan built from
    them) are dropped immediately -> NO_TRADE, and the search for new anchors starts in the same call."""
    now = pd.Timestamp(now)
    st = copy.deepcopy(state)
    # Manual anchors cannot be trusted if the rolling data window begins after
    # the newer anchor: a break may have occurred in the missing interval.
    if K.get("ANCHOR_MODE") == "manual":
        manual = manual_anchors()
        if manual is not None:
            newer = max(pd.Timestamp(manual["high"]["time"]), pd.Timestamp(manual["low"]["time"]))
            if h1.empty or h1.index.min() > newer:
                st.update(status="NO_TRADE", reason="INSUFFICIENT_HISTORY_FOR_MANUAL_ANCHORS",
                          anchors=None, created_at=None)
                return st
    if h4 is None:
        h4 = h4_from_h1(h1, now)
    if st["status"] == "VALID":
        a = st["anchors"]
        b = first_break(h4, a["high"]["price"], a["low"]["price"], pd.Timestamp(st["created_at"]), now)
        if not b:
            return st
        st["history"].append({"event": "ANCHOR_BREAK", "side": b["side"], "time": b["time"].isoformat(), "anchors": a})
        st.update(status="NO_TRADE", reason="ANCHOR_BREAK", anchors=None, created_at=None)
    cand = manual_anchors() if K.get("ANCHOR_MODE") == "manual" else select_anchors(h1, now, h4)
    if cand is None:
        if st["reason"] != "ANCHOR_BREAK":
            st["reason"] = "NO_ANCHORS"
        return st
    newer = max(pd.Timestamp(cand["high"]["time"]), pd.Timestamp(cand["low"]["time"]))
    if first_break(h4, cand["high"]["price"], cand["low"]["price"], newer, now):
        st.update(status="NO_TRADE", reason="ANCHORS_ALREADY_BROKEN")
        return st
    st.update(status="VALID", reason=None, anchors=cand, created_at=now.isoformat())
    st["history"].append({"event": "ANCHORS_SET", "time": now.isoformat(), "anchors": cand})
    return st
