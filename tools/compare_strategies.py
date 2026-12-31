"""Read-only apples-to-apples M5 replay of live A2 and liquidity strategies.
Yahoo 5-minute history is requested at 60 days to avoid the short 5-day sample cap.
Uses the same candle stream per instrument; never sends Telegram messages or edits live state.
"""
import os, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd
import config as C
import strategy as S
import liq, liqx, a2

def load_data(key):
    if key == "gold":
        raw = liq.fetch_m5()
    else:
        p = liqx.PROFILES[key]
        raw = liqx.fetch_market_data(p["code"], p["region"], 1500)
    now = pd.Timestamp.now(tz="UTC")
    with a2.Overrides(key):
        df = S.prepare(raw, now)["df"]
    if df is None or len(df) < 300:
        raise RuntimeError(f"{key}: insufficient closed M5 candles")
    return df

def replay_liq(df, key):
    state = liq.new_state()
    with liqx.Overrides(liqx.PROFILES[key]["name"], liqx.PROFILES[key]["cfg"]) if key != "gold" else _GoldLiq():
        # Re-run the production level and order logic on every historical candle.
        for i in range(len(df)):
            ts = df.index[i]
            row = df.iloc[i]
            for sig in list(state["signals"].values()):
                liq.track(sig, ts, float(row["High"]), float(row["Low"]))
            liq.maybe_create(state, df.iloc[:i+1], i, ts + liq.TF())
    return list(state["signals"].values())

class _GoldLiq:
    def __enter__(self):
        self.values = {"LIQ_TF_MIN":5,"LIQ_PIP_USD":0.10,"LIQ_ORDER_OFFSET_USD":2.0,
                       "LIQ_SL_PIPS":50,"LIQ_TP_PIPS":50,"LIQ_N_TP":4,
                       "LIQ_MIN_DIST":3.0,"LIQ_MAX_DIST":15.0,"LIQ_PENDING_MAX":72,
                       "LIQ_ACTIVE_MAX":864,"LIQ_MAX_PER_DAY":4}
        self.old = {k:getattr(C,k,None) for k in self.values}
        for k,v in self.values.items(): setattr(C,k,v)
        return self
    def __exit__(self,*args):
        for k,v in self.old.items():
            if v is None: delattr(C,k)
            else: setattr(C,k,v)

def liq_r(sig):
    if sig["entry_time"] is None: return None
    hit = int(sig["tp_hit"])
    # 25% scale-out at each of four 1R targets; remainder moves to breakeven after TP1.
    if sig["status"] == "SL" and hit == 0: return -1.0
    if sig["status"] == "TP4": return 2.5
    if hit >= 1: return 0.25 * hit * (hit + 1) / 2
    return None

def replay_a2(df, key):
    st = a2.new_state()
    with a2.Overrides(key):
        for i in range(len(df)):
            ts, row = df.index[i], df.iloc[i]
            # Track existing A2 positions before evaluating a fresh setup.
            for sig in list(st["signals"].values()):
                if sig["status"] != "ACTIVE":
                    continue
                if ts >= a2.E.market_close_after(pd.Timestamp(sig["created"])):
                    sig["status"], sig["close_time"] = "EXPIRED", ts.isoformat()
                else:
                    liq.track(sig, ts, float(row["High"]), float(row["Low"]))
                    if sig["status"] == "SL":
                        st["last_sl"][sig["side"]] = (ts + S.TF).isoformat()
            res = S.evaluate_at(df, i, a2._ctx(st), None)
            if res["status"] != "SIGNAL":
                continue
            st["last_sig"][res["side"]] = res["time_utc"]
            # Production A2 freshness test, evaluated at the current replay candle.
            if abs(float(df["Close"].iloc[i]) - res["reference_price"]) > a2.a2("A2_LATE_ATR") * res["atr"]:
                continue
            sid = st["next_id"]; st["next_id"] += 1
            sig = liq.build_signal(sid, res["side"], "A" + res["time_utc"], res["entry"], pd.Timestamp(res["time_utc"]))
            sig.update(status="ACTIVE", entry_time=ts.isoformat(), kind="market", setup="A")
            st["signals"][str(sid)] = sig
    return list(st["signals"].values())

def a2_r(sig):
    hit = int(sig["tp_hit"])
    if sig["status"] == "SL" and hit == 0: return -1.0
    if hit >= 2: return 3.0 # 50% at 2R and 50% at 4R
    if hit == 1 and sig["status"] == "ENDED": return 1.0 # first half booked, remainder BE
    if hit == 1: return 1.0
    return None

def stats(sigs, calc):
    vals = [calc(s) for s in sigs]
    vals = [v for v in vals if v is not None]
    wins = sum(v > 0 for v in vals); losses = sum(v < 0 for v in vals)
    gp = sum(v for v in vals if v > 0); gl = -sum(v for v in vals if v < 0)
    eq = pd.Series(vals).cumsum()
    dd = float((eq.cummax().clip(lower=0)-eq).max()) if len(eq) else 0.0
    return {"trades":len(vals),"wins":wins,"losses":losses,"win_rate":wins/len(vals) if vals else None,
            "expectancy_R":sum(vals)/len(vals) if vals else None,"profit_factor":gp/gl if gl else None,
            "net_R":sum(vals),"max_drawdown_R":dd,"unresolved":len(sigs)-len(vals)}

def main():
    report = ["ZMAX GLOBAL | SAME-CANDLE M5 STRATEGY COMPARISON",
              "READ ONLY: no Telegram messages, no live state changes.",
              "Same M5 candles per instrument; production entry/level rules; fees and slippage not included.",
              "R accounting: A2 assumes 50% at TP1 (2R), 50% at TP2 (4R); LIQ assumes 25% each at 1R/2R/3R/4R; after TP1 remainder exits at BE.",
              "Only resolved trades are scored; pending/unresolved trades excluded. Results are descriptive, not proof of edge.", ""]
    results = {}
    for key in ("gold","us30","nas100"):
        df = load_data(key)
        aa = replay_a2(df,key)
        ll = replay_liq(df,key)
        sa, sl = stats(aa,a2_r), stats(ll,liq_r)
        results[key] = {"candles":len(df),"from":df.index[0].isoformat(),"to":df.index[-1].isoformat(),
                        "A2":sa,"LIQ":sl}
        report += [f"--- {key.upper()} | {len(df)} closed M5 candles | {df.index[0]} -> {df.index[-1]} ---"]
        for name,st in (("A2",sa),("LIQ",sl)):
            report.append(f"{name}: n={st['trades']} W={st['wins']} L={st['losses']} WR={st['win_rate']} "
                          f"Exp={st['expectancy_R']}R PF={st['profit_factor']} Net={st['net_R']}R "
                          f"MaxDD={st['max_drawdown_R']}R unresolved={st['unresolved']}")
        report.append("")
    report += ["NOTES: B and C are M15 strategies and are intentionally not mixed into this M5 comparison.",
               "A2 and LIQ use different production exit plans; R-normalized assumptions above make this explicit."]
    with open("strategy_comparison.txt","w",encoding="utf-8") as f: f.write("\n".join(report)+"\n")
    with open("strategy_comparison.json","w",encoding="utf-8") as f: json.dump(results,f,indent=2)
    print("\n".join(report))

if __name__ == "__main__": main()
