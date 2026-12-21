"""One system for ALL Gann targets: the 7 horizontal levels AND the 8 angular lines (4 per fan).
A touch on a line is judged exactly like a touch on a level; the only difference is the price of the target:
  level = fixed price,   line = the price of the line during that 5M candle (computed from its two end times).
A touch alone is never a signal; this module only reports what happened (event type, line price, confluence)."""
import pandas as pd
from . import config as K
from .anchors import atr

STEP = pd.Timedelta(minutes=5)
DEFAULTS = {"TOUCH_TOL_ATR": 0.1,          # EXPERIMENTAL: tolerance of a touch, in 5M ATR units
            "CONFLUENCE_TOL_ATR": 0.25,    # EXPERIMENTAL: targets closer than this to the touched price count as confluence
            "ATR_N_5M": 14}
def _p(name):
    return K.SETTINGS.get(name, DEFAULTS[name])

class Target:
    def __init__(self, tid, kind, name, fan=None, label=None, price=None):
        self.id, self.kind, self.name, self.fan, self.label, self.price = tid, kind, name, fan, label, price
    def price_at(self, dual, t):
        return self.price if self.kind == "level" else dual.line_price(self.fan, self.label, t)
    def band(self, dual, t_open, step=STEP):
        if self.kind == "level":
            return (self.price, self.price)
        return dual.line_band(self.fan, self.label, t_open, step)

def build_targets(dual):
    out = [Target("LV:" + "+".join(lv.origins), "level", "+".join(lv.origins), price=lv.price) for lv in dual.sorted_levels()]
    for fan, lab in dual.lines():
        out.append(Target(f"LN:{fan}:{lab}", "line", f"fan{1 if fan == 'up' else 2} {lab}", fan=fan, label=lab))
    return out

def classify(dual, target, prev, cur, tol, step=STEP):
    """prev / cur = {'time': candle open, Open, High, Low, Close} (closed candles). Returns an event dict or None.
    BREAKOUT = the candle CLOSED beyond the target;  SWEEP = the wick went beyond it by more than the tolerance but the close came back;
    TOUCH = the price reached the target (within the tolerance) without crossing it.  A wick alone is never a breakout."""
    p_prev = target.price_at(dual, prev["time"] + step)
    p_cur = target.price_at(dual, cur["time"] + step)
    lo, hi = target.band(dual, cur["time"], step)
    if prev["Close"] == p_prev:
        return None
    if prev["Close"] < p_prev:                                   # the price was below the target and rises towards it
        if cur["High"] < lo - tol:
            return None
        kind = "BREAKOUT" if cur["Close"] > p_cur else "SWEEP" if cur["High"] > hi + tol else "TOUCH"
        direction = "UP"
    else:
        if cur["Low"] > hi + tol:
            return None
        kind = "BREAKOUT" if cur["Close"] < p_cur else "SWEEP" if cur["Low"] < lo - tol else "TOUCH"
        direction = "DOWN"
    return {"target": target.id, "name": target.name, "kind": target.kind, "fan": target.fan, "label": target.label,
            "event": kind, "direction": direction, "time": cur["time"].isoformat(), "line_price": p_cur,
            "candle": {k: cur[k] for k in ("Open", "High", "Low", "Close")}}

def scan(dual, df5, now, since=None, targets=None):
    """Events of every CLOSED 5M candle (index = open time, UTC), oldest first. The tolerance of a candle uses the ATR known BEFORE it
    (no look-ahead). Every event lists the other targets that sit close to the touched price: that is the confluence record."""
    d = df5[df5.index + STEP <= pd.Timestamp(now)]
    targets = targets or build_targets(dual)
    a = atr(d, _p("ATR_N_5M")).shift(1)
    rows = d.to_dict("records")
    events = []
    for i in range(1, len(d)):
        t = d.index[i]
        if since is not None and t < pd.Timestamp(since):
            continue
        av = a.iloc[i]
        if av != av:                                            # ATR not available yet
            continue
        tol, ctol = _p("TOUCH_TOL_ATR") * av, _p("CONFLUENCE_TOL_ATR") * av
        prev, cur = dict(rows[i - 1], time=d.index[i - 1]), dict(rows[i], time=t)
        got = [e for e in (classify(dual, tg, prev, cur, tol) for tg in targets) if e]
        if not got:
            continue
        close_t = t + STEP
        for e in got:
            near = [tg.id for tg in targets if tg.id != e["target"] and abs(tg.price_at(dual, close_t) - e["line_price"]) <= ctol]
            e["confluence"] = sorted(set(near) | {x["target"] for x in got if x is not e})
            e["confluence_count"] = len(e["confluence"])
        events += sorted(got, key=lambda x: x["target"])
    return events

def log_line(e):
    src = "level" if e["kind"] == "level" else f"line {e['name']}"
    return (f"{e['time']} | {src} | {e['event']} {e['direction']} | price {e['line_price']:.4f} | "
            f"confluence {e['confluence_count']}: {','.join(e['confluence']) or '-'}")
