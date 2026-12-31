"""Chronological 799-candle Brent backtest. No Telegram delivery."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import liq
import liqx
from brent_feed import fetch_brent_ohlc

frame = fetch_brent_ohlc("5M", limit=800).tail(799)
profile = dict(liqx.PROFILES["brent"]["cfg"])
profile["LIQ_TP_PIPS"] = profile["LIQ_SL_PIPS"]
liqx.PROFILES["brent"]["cfg"]["LIQ_TP_PIPS"] = profile["LIQ_TP_PIPS"]

state = liq.new_state()
events = []
with liqx.Overrides("BRENT", profile):
    # Each bar is revealed only after its close. Existing orders are tracked
    # on the current bar before new signals are created at that bar's close.
    for i in range(len(frame)):
        ts = frame.index[i]
        row = frame.iloc[i]
        for sig in list(state["signals"].values()):
            events.extend(liq.track(sig, ts, float(row["High"]), float(row["Low"])))
        if i >= 2 * liq.cfg("LIQ_PIVOT_L") + 1:
            events.extend(liq.maybe_create(state, frame.iloc[:i+1], i, ts + liq.TF()))

signals = list(state["signals"].values())
entries = [s for s in signals if s["entry_time"] is not None]
terminal = [s for s in entries if s["status"] in ("SL", "TP4", "ENDED", "EXPIRED")]
sl_count = sum(s["status"] == "SL" for s in terminal)
tp4_count = sum(s["status"] == "TP4" for s in terminal)
ended_count = sum(s["status"] == "ENDED" for s in terminal)
expired_count = sum(s["status"] == "EXPIRED" for s in terminal)
pending = sum(s["status"] == "PENDING" for s in signals)
cancelled = sum(s["status"] == "CANCELLED" for s in signals)

# Equal 25% scale-outs at each target. After TP1, remaining risk is moved
# to break-even as implemented by the existing tracker. This is a model
# assumption, not an execution guarantee.
results = []
for s in terminal:
    n = int(s["tp_hit"])
    if s["status"] == "SL":
        r = -1.0
    else:
        r = sum((k + 1) * 0.25 for k in range(n))
    results.append(r)

wins = sum(x > 0 for x in results)
losses = sum(x < 0 for x in results)
gross_profit = sum(x for x in results if x > 0)
gross_loss = -sum(x for x in results if x < 0)
pf = gross_profit / gross_loss if gross_loss else float("inf") if gross_profit else 0.0
expectancy = sum(results) / len(results) if results else 0.0
equity = peak = max_dd = 0.0
for value in results:
    equity += value
    peak = max(peak, equity)
    max_dd = max(max_dd, peak - equity)

print("BRENT_BACKTEST_799")
print(f"candles={len(frame)} from={frame.index[0].isoformat()} to={frame.index[-1].isoformat()}")
print(f"tp_distance_usd={profile['LIQ_TP_PIPS'] * profile['LIQ_PIP_USD']:.2f} sl_distance_usd={profile['LIQ_SL_PIPS'] * profile['LIQ_PIP_USD']:.2f}")
print(f"signals={len(signals)} entries={len(entries)} closed_trades={len(results)}")
print(f"SL={sl_count} TP4={tp4_count} partial_or_BE={ended_count} expired_after_entry={expired_count}")
print(f"pending={pending} cancelled_before_entry={cancelled}")
print(f"wins={wins} losses={losses} win_rate_pct={(100*wins/len(results)) if results else 0:.2f}")
print(f"profit_factor={pf:.3f} expectancy_R={expectancy:.3f} net_R={sum(results):.3f} max_drawdown_R={max_dd:.3f}")
print("TP1_TP2_TP3_TP4=" + ",".join(str(sum(s["tp_hit"] >= k for s in entries)) for k in range(1,5)))
if len(results) < 10:
    print("WARNING=Too few closed trades for meaningful performance conclusions")
print("NOTE=No spread/slippage/commission model; results are gross and illustrative.")
