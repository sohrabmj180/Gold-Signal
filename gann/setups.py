"""Gann entry setups on CLOSED 5M candles: Reversal and Breakout state machines.  A touch of a level / angular line is NEVER a signal by
itself; the owner's mandatory steps must all happen, in order.  The same rules apply to every target (7 levels + 8 lines, both fans).

REVERSAL (price reached a target):  Liquidity Sweep -> CHoCH (a CLOSE beyond the last opposite swing) -> Displacement (on the CHoCH candle or
  within 3 candles) -> Pullback into the FVG (or the broken zone) -> a 5M candle closing in the trade direction -> ENTRY_CONFIRMED (entry = NEXT open).
  Sweep without CHoCH = no trade, CHoCH without Displacement = wait, CHoCH + Displacement without Pullback = no chasing.
BREAKOUT (a 5M candle CLOSED beyond a target):  Displacement -> Pullback to the broken target -> the level HOLDS -> confirmation candle in the
  breakout direction -> ENTRY_CONFIRMED.
Stop = structural (behind the sweep extreme / behind the pullback extreme) + a buffer; a stop that is too far removes the trade.
Every number below is EXPERIMENTAL (starting value for shadow / backtest) and can be overridden in gann_settings.json via config."""
import pandas as pd
from . import config as K
from .anchors import atr

STEP = pd.Timedelta(minutes=5)
DEFAULTS = {
    "SWING_N": 3, "SWEEP_LOOKBACK": 36, "SWEEP_WINDOW": 12, "CHOCH_WINDOW": 24, "DISP_WINDOW": 3, "PULLBACK_WINDOW": 24,
    "DISP_BODY_RATIO": 0.6, "DISP_BODY_MULT": 1.5, "DISP_BODY_LOOKBACK": 20, "DISP_ATR_MULT": 0.8, "DISP_CLOSE_ATR": 0.1, "DISP_CLOSE_ZONE": 0.25,
    "FVG_MIN_ATR": 0.1, "ZONE_ATR": 0.25, "HOLD_ATR": 0.1, "SL_BUFFER_ATR": 0.1, "MAX_RISK_ATR": 3.0, "MAX_ACTIVE": 8, "ATR_N_5M": 14,
    "SCORE_POINTS": {"sweep": 2, "choch": 2, "displacement": 2, "fvg": 1, "confluence": 2},
}
def _p(name):
    return K.SETTINGS.get(name, DEFAULTS[name])

def swings(df, i, n, lookback):
    """Confirmed fractal swings (n candles on each side) usable at candle i: returns (highs, lows) as lists of positions k <= i - n."""
    hi, lo = df["High"].values, df["Low"].values
    hs, ls = [], []
    for k in range(max(n, i - lookback), i - n + 1):
        if hi[k] > hi[k - n:k].max() and hi[k] > hi[k + 1:k + n + 1].max():
            hs.append(k)
        if lo[k] < lo[k - n:k].min() and lo[k] < lo[k + 1:k + n + 1].min():
            ls.append(k)
    return hs, ls

def is_displacement(df, a, k, side, ref):
    """Measurable displacement of candle k in the trade direction. ref = the level that must be closed beyond. Returns (ok, numbers)."""
    o, h, l, c = (float(df[x].iloc[k]) for x in ("Open", "High", "Low", "Close"))
    rng, body, av = h - l, abs(c - o), float(a.iloc[k])
    if rng <= 0 or av != av:
        return False, {}
    prev = (df["Close"] - df["Open"]).abs().iloc[max(0, k - _p("DISP_BODY_LOOKBACK")):k]
    med = float(prev.median()) if len(prev) >= 5 else float("nan")
    sell = side == "SELL"
    num = {"body_ratio": round(body / rng, 4), "body_vs_median": None if med != med or med == 0 else round(body / med, 3),
           "body_atr": round(body / av, 3), "close_beyond_atr": round(((ref - c) if sell else (c - ref)) / av, 3)}
    ok = ((c < o) if sell else (c > o)) \
        and body / rng >= _p("DISP_BODY_RATIO") \
        and ((med == med and med > 0 and body >= _p("DISP_BODY_MULT") * med) or body >= _p("DISP_ATR_MULT") * av) \
        and ((ref - c) if sell else (c - ref)) >= _p("DISP_CLOSE_ATR") * av \
        and (((c - l) if sell else (h - c)) <= _p("DISP_CLOSE_ZONE") * rng)
    return bool(ok), num

class Engine:
    """Holds the active setups. step() is called once per CLOSED candle, oldest first. price_fn(target_id, time) = price of the target at that time."""
    def __init__(self, price_fn):
        self.price_fn, self.active, self.nid = price_fn, [], 1

    # ---- persistence (plain JSON types) ----
    def to_dict(self):
        return {"active": self.active, "nid": self.nid}
    @classmethod
    def from_dict(cls, price_fn, d):
        e = cls(price_fn); e.active, e.nid = d.get("active", []), d.get("nid", 1); return e

    def _tr(self, s, t, new, reason, out, **extra):
        out["log"].append({"time": t.isoformat(), "setup": s["id"], "type": s["type"], "target": s["target"], "side": s["side"],
                           "from": s["state"], "to": new, "reason": reason, **extra})
        s["state"] = new

    def step(self, df, a, i, events):
        """df: closed candles (index = open time UTC); a = ATR series (already shifted: known before each candle); i = position of the candle."""
        out = {"log": [], "signals": []}
        t = df.index[i]
        for e in events:
            self._spawn(e, t, out)
        for s in list(self.active):
            if s["state"] in ("NO_TRADE", "ENTRY_CONFIRMED"):
                continue
            (self._reversal if s["type"] == "REVERSAL" else self._breakout)(s, df, a, i, out, t)
        self.active = [s for s in self.active if s["state"] not in ("NO_TRADE", "ENTRY_CONFIRMED")]
        return out

    def _spawn(self, e, t, out):
        ev = e["event"]
        if ev in ("TOUCH", "SWEEP"):
            typ, side = "REVERSAL", "SELL" if e["direction"] == "UP" else "BUY"          # price arrived at a target from below -> sell, from above -> buy
        elif ev == "BREAKOUT":
            typ, side = "BREAKOUT", "BUY" if e["direction"] == "UP" else "SELL"
        else:
            return
        if any(s["type"] == typ and s["target"] == e["target"] and s["side"] == side for s in self.active) or len(self.active) >= _p("MAX_ACTIVE"):
            return
        s = {"id": self.nid, "type": typ, "side": side, "target": e["target"], "name": e["name"], "state": "WAITING_FOR_LEVEL",
             "created": t.isoformat(), "trigger": {"event": ev, "line_price": e["line_price"], "confluence": e.get("confluence", []),
                                                  "confluence_count": e.get("confluence_count", 0)}}
        self.nid += 1
        self.active.append(s)
        self._tr(s, t, "WAITING_FOR_LEVEL" if typ == "REVERSAL" else "BREAKOUT_CLOSE_CONFIRMED",
                 f"{ev} {e['direction']} on {e['name']} at {e['line_price']:.4f}", out)

    # ---------------------------------------------------------------- helpers
    def _pos(self, df, iso):
        try:
            return df.index.get_loc(pd.Timestamp(iso))
        except KeyError:
            return None

    def _zone(self, s, df, a, k):
        """Pullback zone once candle k+1 is closed: FVG built by (k-1, k, k+1) if it exists, else the broken zone around the reference."""
        av = float(a.iloc[k + 1])
        sell = s["side"] == "SELL"
        if sell:
            lo_g, hi_g = float(df["High"].iloc[k + 1]), float(df["Low"].iloc[k - 1])                  # bearish FVG: High(3) < Low(1)
        else:
            lo_g, hi_g = float(df["High"].iloc[k - 1]), float(df["Low"].iloc[k + 1])                  # bullish FVG: Low(3) > High(1)
        if hi_g - lo_g >= _p("FVG_MIN_ATR") * av and hi_g > lo_g:
            return {"kind": "FVG", "lo": lo_g, "hi": hi_g}
        return {"kind": "BREAK", "lo": None, "hi": None}

    def _band(self, s, t_close, av):
        z = s["zone"]
        if z["kind"] == "FVG":
            return z["lo"], z["hi"]
        ref = s["ref_price"] if s["type"] == "REVERSAL" else self.price_fn(s["target"], t_close)
        return ref - _p("ZONE_ATR") * av, ref + _p("ZONE_ATR") * av

    def _finish(self, s, df, a, i, out, t, sl_anchor):
        """Entry confirmed on candle i: structural stop, risk checks, R-based ladder (reference prices; the real entry is the NEXT open)."""
        av, sell = float(a.iloc[i]), s["side"] == "SELL"
        ref = float(df["Close"].iloc[i])
        sl = sl_anchor + _p("SL_BUFFER_ATR") * av if sell else sl_anchor - _p("SL_BUFFER_ATR") * av
        risk = (sl - ref) if sell else (ref - sl)
        if risk <= 0:
            return self._tr(s, t, "NO_TRADE", "SL_INVALID: the structural stop is not behind the entry", out)
        if risk > _p("MAX_RISK_ATR") * av:
            return self._tr(s, t, "NO_TRADE", f"RISK_TOO_WIDE: risk {risk:.4f} > {_p('MAX_RISK_ATR')} ATR ({av:.4f})", out)
        f = s["factors"]
        f["confluence"] = s["trigger"]["confluence_count"]
        pts = _p("SCORE_POINTS")
        score = sum(pts[k] for k in ("sweep", "choch", "displacement", "fvg") if f.get(k)) + (pts["confluence"] if f["confluence"] >= 1 else 0)
        sgn = -1 if sell else 1
        sig = {"setup": s["id"], "type": s["type"], "side": s["side"], "target": s["target"], "name": s["name"],
               "time": (t + STEP).isoformat(), "candle_time": t.isoformat(), "entry_basis": "next_open", "reference_price": ref, "sl": sl, "risk": risk,
               "tps": [ref + sgn * k * risk for k in (1, 2, 3, 4)], "r_multiples": [1, 2, 3, 4], "factors": dict(f), "score": score,
               "zone": s["zone"], "reasons": s["reasons"], "trigger": s["trigger"], "atr": av}
        out["signals"].append(sig)
        self._tr(s, t, "ENTRY_CONFIRMED", f"entry on the next open; stop {sl:.4f}, risk {risk:.4f}, score {score}", out)

    # ---------------------------------------------------------------- REVERSAL
    def _reversal(self, s, df, a, i, out, t):
        n, sell = _p("SWING_N"), s["side"] == "SELL"
        hi, lo, cl, op = (float(df[x].iloc[i]) for x in ("High", "Low", "Close", "Open"))
        c0 = self._pos(df, s["created"])
        if c0 is None:
            return self._tr(s, t, "NO_TRADE", "EXPIRED: the setup is older than the data window", out)
        st = s["state"]
        if st == "WAITING_FOR_LEVEL":                                           # level reached -> wait for the liquidity sweep
            if i - c0 > _p("SWEEP_WINDOW"):
                return self._tr(s, t, "NO_TRADE", "NO_SWEEP: no liquidity sweep after the level was reached", out)
            hs, ls = swings(df, i - 1, n, _p("SWEEP_LOOKBACK"))
            ks = hs if sell else ls
            if not ks:
                return
            k = ks[-1]
            sw = float(df["High"].iloc[k]) if sell else float(df["Low"].iloc[k])      # the short-term high (sell) / low (buy)
            swept = (hi > sw and cl < sw) if sell else (lo < sw and cl > sw)
            if swept:
                opp = (ls if sell else hs)
                opp = [x for x in opp if x < i]
                if not opp:
                    return
                kref = opp[-1]
                s.update(sweep_t=t.isoformat(), sweep_extreme=hi if sell else lo, swing_level=sw,
                         choch_ref=float(df["Low"].iloc[kref]) if sell else float(df["High"].iloc[kref]), ref_price=sw,
                         factors={"sweep": True}, reasons=[f"liquidity sweep of {sw:.4f}"])
                self._tr(s, t, "LIQUIDITY_SWEEP_DETECTED", f"wick beyond {sw:.4f}, close back inside; extreme {s['sweep_extreme']:.4f}", out)
                self._tr(s, t, "WAITING_FOR_CHOCH", f"waiting for a close beyond {s['choch_ref']:.4f}", out)
            return
        sweep_i = self._pos(df, s["sweep_t"])
        if sweep_i is None:
            return self._tr(s, t, "NO_TRADE", "EXPIRED: the setup is older than the data window", out)
        if (cl > s["sweep_extreme"]) if sell else (cl < s["sweep_extreme"]):    # price closed beyond the sweep extreme: the idea is dead
            return self._tr(s, t, "NO_TRADE", "INVALIDATED: closed beyond the sweep extreme", out)
        if st == "WAITING_FOR_CHOCH":
            if i - sweep_i > _p("CHOCH_WINDOW"):
                return self._tr(s, t, "NO_TRADE", "SWEEP_WITHOUT_CHOCH: no close beyond the structure in time", out)
            if (cl < s["choch_ref"]) if sell else (cl > s["choch_ref"]):
                s["choch_t"] = t.isoformat(); s["factors"]["choch"] = True
                s["reasons"].append(f"CHoCH: close beyond {s['choch_ref']:.4f}")
                self._tr(s, t, "CHOCH_CONFIRMED", f"close {cl:.4f} beyond {s['choch_ref']:.4f}", out)
                self._tr(s, t, "WAITING_FOR_DISPLACEMENT", "CHoCH without displacement = wait", out)
                st = "WAITING_FOR_DISPLACEMENT"
            else:
                return
        if st == "WAITING_FOR_DISPLACEMENT":
            choch_i = self._pos(df, s["choch_t"])
            if i - choch_i > _p("DISP_WINDOW"):
                return self._tr(s, t, "NO_TRADE", "CHOCH_WITHOUT_DISPLACEMENT: no displacement within the window", out)
            ok, num = is_displacement(df, a, i, s["side"], s["choch_ref"])
            if not ok:
                return
            s.update(disp_t=t.isoformat()); s["factors"]["displacement"] = True
            s["reasons"].append("displacement " + str(num))
            return self._tr(s, t, "DISPLACEMENT_CONFIRMED", str(num), out)
        if st == "DISPLACEMENT_CONFIRMED":
            k = self._pos(df, s["disp_t"])
            if i == k + 1:                                                       # the third FVG candle is now closed
                s["zone"] = self._zone(s, df, a, k)
                s["factors"]["fvg"] = s["zone"]["kind"] == "FVG"
                s["reasons"].append("pullback zone: " + s["zone"]["kind"])
                s["pb_from"] = i + 1
                self._tr(s, t, "WAITING_FOR_PULLBACK", f"zone {s['zone']['kind']}", out)
            return
        if st == "WAITING_FOR_PULLBACK":
            if i < s["pb_from"]:
                return
            k = self._pos(df, s["disp_t"])
            if i - k > _p("DISP_WINDOW") + _p("PULLBACK_WINDOW"):
                return self._tr(s, t, "NO_TRADE", "NO_PULLBACK: no pullback in time (chasing is forbidden)", out)
            zlo, zhi = self._band(s, t + STEP, float(a.iloc[i]))
            entered = (hi >= zlo) if sell else (lo <= zhi)
            s["entered"] = s.get("entered", False) or entered
            if s["entered"] and ((cl < op) if sell else (cl > op)):
                return self._finish(s, df, a, i, out, t, s["sweep_extreme"])

    # ---------------------------------------------------------------- BREAKOUT
    def _breakout(self, s, df, a, i, out, t):
        sell = s["side"] == "SELL"
        hi, lo, cl, op = (float(df[x].iloc[i]) for x in ("High", "Low", "Close", "Open"))
        c0 = self._pos(df, s["created"])
        if c0 is None:
            return self._tr(s, t, "NO_TRADE", "EXPIRED: the setup is older than the data window", out)
        st, av = s["state"], float(a.iloc[i])
        lvl = self.price_fn(s["target"], t + STEP)                                  # price of the broken target at this candle's close
        s.setdefault("factors", {}); s.setdefault("reasons", [f"close beyond {s['name']}"])
        if st == "BREAKOUT_CLOSE_CONFIRMED":
            if i - c0 > _p("DISP_WINDOW"):
                return self._tr(s, t, "NO_TRADE", "BREAKOUT_WITHOUT_DISPLACEMENT: no displacement within the window", out)
            ok, num = is_displacement(df, a, i, s["side"], lvl)
            if not ok:
                return
            s["disp_t"] = t.isoformat(); s["factors"]["displacement"] = True; s["reasons"].append("displacement " + str(num))
            return self._tr(s, t, "DISPLACEMENT_CONFIRMED", str(num), out)
        if st == "DISPLACEMENT_CONFIRMED":
            k = self._pos(df, s["disp_t"])
            if i == k + 1:
                s["zone"] = self._zone(s, df, a, k)
                s["factors"]["fvg"] = s["zone"]["kind"] == "FVG"; s["reasons"].append("pullback zone: " + s["zone"]["kind"])
                s["pb_from"] = i + 1
                self._tr(s, t, "WAITING_FOR_PULLBACK", f"zone {s['zone']['kind']}", out)
            return
        if st == "WAITING_FOR_PULLBACK":
            if i < s["pb_from"]:
                return
            k = self._pos(df, s["disp_t"])
            if i - k > _p("PULLBACK_WINDOW") + 1:
                return self._tr(s, t, "NO_TRADE", "NO_PULLBACK: no pullback in time (chasing is forbidden)", out)
            if (cl > lvl + _p("HOLD_ATR") * av) if sell else (cl < lvl - _p("HOLD_ATR") * av):
                return self._tr(s, t, "NO_TRADE", "LEVEL_NOT_HELD: the broken level was lost on a close", out)
            zlo, zhi = self._band(s, t + STEP, av)
            if (hi >= zlo) if sell else (lo <= zhi):
                s["pb_ext"] = max(s.get("pb_ext", hi), hi) if sell else min(s.get("pb_ext", lo), lo)    # structural pullback extreme
                s["entered"] = True
            if s.get("entered") and ((cl < op and cl <= lvl) if sell else (cl > op and cl >= lvl)):
                return self._finish(s, df, a, i, out, t, s["pb_ext"])
