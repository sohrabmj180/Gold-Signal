"""Gann trade management (the owner's rules).  Pure and candle by candle on CLOSED 5M candles.
  * Entry = the OPEN of the candle after the confirmation.  Risk R = |entry - stop|.  TP1..TP4 = entry +/- 1R, 2R, 3R, 4R (1R apart).
  * Volume: 25% closes at each target (configurable).  TP4 ends the trade ("full TP").
  * BEFORE TP1: the stop is live -> STOP_LOSS (a message with a chart is due).
  * AFTER TP1: the stop of the rest moves to the entry.  A return to the entry closes the rest as BREAK_EVEN_AFTER_TP1: it goes to the
    history only - NEVER a stop message.  Every target is announced once and reaching one never removes the later ones.
  * A candle that touches the stop (or the break-even) AND a target is AMBIGUOUS: the conservative result is used (stop / break-even first) and flagged.
  * Costs: SPREAD (BUY pays the ask, SELL pays the ask when it exits) and SLIPPAGE (against you on entry) are settings; both default to 0 here and are
    set by the backtest.  A stop that is invalid or too wide at the real entry cancels the trade."""
import pandas as pd
from . import config as K

STEP = pd.Timedelta(minutes=5)
DEFAULTS = {"TP_FRACTIONS": [0.25, 0.25, 0.25, 0.25], "SPREAD": 0.0, "SLIPPAGE": 0.0, "MAX_RISK_ATR": 3.0}
FINAL = ("TP4_HIT", "STOP_LOSS", "BREAK_EVEN_AFTER_TP1", "CANCELLED", "INVALIDATED")
def _p(name):
    return K.SETTINGS.get(name, DEFAULTS[name])

class TradeBook:
    def __init__(self, trades=None, nid=1):
        self.trades, self.nid = trades if trades is not None else [], nid

    def to_dict(self):
        return {"trades": self.trades, "nid": self.nid}
    @classmethod
    def from_dict(cls, d):
        return cls(d.get("trades", []), d.get("nid", 1))

    def open_from_signal(self, sig, symbol):
        """A confirmed setup becomes a trade that WAITS for the next candle's open. The same setup is never opened twice."""
        if any(t["setup"] == sig["setup"] and t["signal_time"] == sig["candle_time"] and t["type"] == sig["type"] for t in self.trades):
            return None
        tr = {"id": self.nid, "symbol": symbol, "type": sig["type"], "side": sig["side"], "target": sig["target"], "name": sig["name"],
              "setup": sig["setup"], "state": "WAITING_FOR_ENTRY", "signal_time": sig["candle_time"], "ref_price": sig["reference_price"],
              "sl": sig["sl"], "sl_now": sig["sl"], "atr": sig["atr"], "score": sig["score"], "reasons": sig["reasons"], "factors": sig["factors"],
              "entry": None, "risk": None, "tps": [], "tp_hit": 0, "remaining": 1.0, "realized_r": 0.0, "result_r": None, "ambiguous": False,
              "open_time": None, "close_time": None, "history": [{"time": sig["time"], "state": "WAITING_FOR_ENTRY", "note": "signal confirmed"}]}
        self.nid += 1
        self.trades.append(tr)
        return tr

    def open_trades(self):
        return [t for t in self.trades if t["state"] not in FINAL]

    def invalidate_waiting(self, ts, reason):
        """Trades that have not entered yet are dropped when their anchors are broken (open positions keep being managed)."""
        ev = []
        for t in self.trades:
            if t["state"] == "WAITING_FOR_ENTRY":
                self._set(t, ts, "INVALIDATED", reason)
                ev.append(self._ev(t, ts, "INVALIDATED", None, False, reason))
        return ev

    # ------------------------------------------------------------------
    def _set(self, t, ts, state, note):
        t["state"] = state
        t["history"].append({"time": pd.Timestamp(ts).isoformat(), "state": state, "note": note})

    def _ev(self, t, ts, typ, price, message, note="", ambiguous=False):
        return {"trade": t["id"], "time": pd.Timestamp(ts).isoformat(), "type": typ, "price": price, "state": t["state"], "message": message,
                "note": note, "ambiguous": ambiguous, "tp_hit": t["tp_hit"], "result_r": t["result_r"]}

    def on_candle(self, ts, o, h, l, c):
        """Feed ONE closed candle (ts = its open time). Returns the events it caused, in order."""
        ts, ev = pd.Timestamp(ts), []
        spread, slip, fr = _p("SPREAD"), _p("SLIPPAGE"), _p("TP_FRACTIONS")
        for t in self.trades:
            if t["state"] in FINAL:
                continue
            sell = t["side"] == "SELL"
            if t["state"] == "WAITING_FOR_ENTRY":
                sig_t = pd.Timestamp(t["signal_time"])
                if ts <= sig_t:
                    continue
                if ts != sig_t + STEP:
                    self._set(t, ts, "CANCELLED", "MISSED_ENTRY: the candle after the confirmation is not available")
                    ev.append(self._ev(t, ts, "CANCELLED", None, False, t["history"][-1]["note"]))
                    continue
                entry = (o - slip) if sell else (o + spread + slip)                 # BUY pays the ask, SELL sells at the bid
                risk = (t["sl"] - entry) if sell else (entry - t["sl"])
                if risk <= 0 or risk > _p("MAX_RISK_ATR") * t["atr"]:
                    why = "SL_INVALID_AT_ENTRY" if risk <= 0 else f"RISK_TOO_WIDE_AT_ENTRY: {risk:.4f}"
                    self._set(t, ts, "CANCELLED", why)
                    ev.append(self._ev(t, ts, "CANCELLED", entry, False, why))
                    continue
                sgn = -1 if sell else 1
                t.update(entry=entry, risk=risk, tps=[entry + sgn * k * risk for k in (1, 2, 3, 4)], open_time=ts.isoformat())
                self._set(t, ts, "ACTIVE", f"entry {entry:.4f} on the open; stop {t['sl']:.4f}; R {risk:.4f}")
                ev.append(self._ev(t, ts, "ENTRY", entry, False, t["history"][-1]["note"]))
            # ---- managing an open trade on this candle ----
            sl_hit = (h + spread >= t["sl_now"]) if sell else (l <= t["sl_now"])
            tp_reached = lambda k: (l + spread <= t["tps"][k - 1]) if sell else (h >= t["tps"][k - 1])
            started_after_tp1 = t["tp_hit"] >= 1                                       # decided BEFORE this candle's targets are processed
            if not started_after_tp1:
                if sl_hit:
                    amb = any(tp_reached(k) for k in range(1, 5))
                    t["result_r"], t["realized_r"], t["remaining"], t["close_time"] = -1.0, -1.0, 0.0, ts.isoformat()
                    t["ambiguous"] = t["ambiguous"] or amb
                    self._set(t, ts, "STOP_LOSS", "stop hit before TP1" + (" (the candle also touched a target: conservative = stop first)" if amb else ""))
                    ev.append(self._ev(t, ts, "STOP_LOSS", t["sl_now"], True, t["history"][-1]["note"], amb))
                    continue
            else:
                be_hit = (h + spread >= t["entry"]) if sell else (l <= t["entry"])
                if be_hit:
                    amb = any(tp_reached(k) for k in range(t["tp_hit"] + 1, 5))
                    t["result_r"], t["remaining"], t["close_time"] = round(t["realized_r"], 10), 0.0, ts.isoformat()
                    t["ambiguous"] = t["ambiguous"] or amb
                    self._set(t, ts, "BREAK_EVEN_AFTER_TP1", f"price returned to the entry after TP{t['tp_hit']}: the rest closed at break-even"
                              + (" (ambiguous candle: break-even first)" if amb else ""))
                    ev.append(self._ev(t, ts, "BREAK_EVEN_AFTER_TP1", t["entry"], False, t["history"][-1]["note"], amb))   # history only: no message
                    continue
            for k in range(t["tp_hit"] + 1, 5):
                if not tp_reached(k):
                    break
                t["tp_hit"] = k
                t["realized_r"] += fr[k - 1] * k
                t["remaining"] = max(0.0, t["remaining"] - fr[k - 1])
                if k == 1:
                    t["sl_now"] = t["entry"]                                            # the stop of the remaining volume goes to the entry
                if k == 4:
                    t["result_r"], t["close_time"] = round(t["realized_r"], 10), ts.isoformat()
                self._set(t, ts, f"TP{k}_HIT", f"TP{k} {t['tps'][k - 1]:.4f} touched; {int(fr[k - 1] * 100)}% closed; realized {t['realized_r']:.3f}R")
                ev.append(self._ev(t, ts, f"TP{k}", t["tps"][k - 1], True, t["history"][-1]["note"]))
        return ev

# ---------------------------------------------------------------------- message texts (a channel send is NOT connected yet)
def _fmt(p):
    return f"{p:.2f}" if abs(p) >= 100 else f"{p:.4f}"

def signal_text(t):
    kind = {"REVERSAL": "Reversal", "BREAKOUT": "Breakout"}[t["type"]]
    tps = t["tps"] or [t["ref_price"] + (-1 if t["side"] == "SELL" else 1) * k * abs(t["ref_price"] - t["sl"]) for k in (1, 2, 3, 4)]
    return "\n".join([f"Gann Dual Fan | {t['symbol']} | {t['side']} | {kind}", f"Entry: {_fmt(t['entry'] or t['ref_price'])}" + ("" if t["entry"] else " (next candle open)"),
                      f"SL: {_fmt(t['sl'])}"] + [f"TP{k + 1}: {_fmt(p)}" for k, p in enumerate(tps)] +
                     [f"R: {_fmt(t['risk'] if t['risk'] else abs(t['ref_price'] - t['sl']))}", "Why: " + "; ".join(t["reasons"][:4])])

def target_text(t, k):
    rows = [f"TP{i} {'✅' if i <= t['tp_hit'] else '⏳'} {_fmt(p)}" for i, p in enumerate(t["tps"], 1)]
    head = "Gann Dual Fan | FULL TP 🎯" if k == 4 else f"Gann Dual Fan | TP{k} HIT"
    return "\n".join([head, f"{t['symbol']} {t['side']}  entry {_fmt(t['entry'])}  SL {_fmt(t['sl'])}"] + rows + [f"Realized: {t['realized_r']:+.2f}R"])

def stop_text(t):
    return "\n".join(["Gann Dual Fan | STOP LOSS", f"{t['symbol']} {t['side']}  entry {_fmt(t['entry'])}", f"Stop: {_fmt(t['sl'])}", "Result: -1.00R",
                      f"Closed: {t['close_time']}"])
