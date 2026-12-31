"""Exploratory, read-only strategy tests for XAUUSD M15 and NAS100 M5.
Uses production data vendors; no Telegram, no live-state changes.
Rules and cost assumptions are printed in the report. Small samples are explicitly flagged.
"""
import os, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd
import requests
import config as C
import strategy as S
import liqx
from brent_feed import fetch_oanda_cfd_ohlc

def gold_data():
    # Prefer the configured Twelve Data spot feed. If its credential is rejected,
    # try FXEmpire/OANDA XAU/USD M15; never silently substitute a different market.
    try:
        frame = S.fetch_raw().sort_index()
        frame.attrs["source"] = "TwelveData XAU/USD spot"
        return frame
    except Exception as primary:
        print(f"TwelveData Gold unavailable: {type(primary).__name__}: {primary}")
    frame = fetch_oanda_cfd_ohlc("XAU/USD", "15M", limit=800)
    frame.attrs["source"] = "FXEmpire/OANDA XAU/USD CFD"
    return frame.sort_index()

def nas_data():
    # Production NAS100/USD FXEmpire/OANDA CFD feed, M5.
    return liqx.fetch_market_data("NAS100", "GB", 800).sort_index()

def indicators(df):
    d=df.copy()
    c,h,l=d.Close,d.High,d.Low
    pc=c.shift(1)
    tr=pd.concat([h-l,(h-pc).abs(),(l-pc).abs()],axis=1).max(axis=1)
    d["atr"]=tr.ewm(alpha=1/14,adjust=False).mean()
    d["ema50"]=c.ewm(span=50,adjust=False).mean()
    d["ema200"]=c.ewm(span=200,adjust=False).mean()
    delta=c.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/2,adjust=False).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/2,adjust=False).mean()
    rs=gain/loss.replace(0,np.nan)
    d["rsi2"]=(100-100/(1+rs)).where(loss>0,100.0)
    d["bbmid"]=c.rolling(20).mean()
    sd=c.rolling(20).std(ddof=0)
    d["bbup"]=d.bbmid+2*sd
    d["bbdn"]=d.bbmid-2*sd
    d["kelmid"]=c.ewm(span=20,adjust=False).mean()
    d["kelup"]=d.kelmid+1.5*d.atr
    d["keldn"]=d.kelmid-1.5*d.atr
    d["squeeze_on"]=(d.bbup<d.kelup)&(d.bbdn>d.keldn)
    return d.replace([np.inf,-np.inf],np.nan)

def simulate(df, entries, stop_dist, target_r, max_bars, spread, slippage, exit_signals=None, label=""):
    # Signal on close i; enter at next candle open. Stop wins if stop and target touch in same candle.
    trades=[]
    idx=df.index
    next_available_index=0
    for i,side in entries:
        # One position at a time: the next entry must occur after the prior exit.
        if i+1>=len(df) or i+1<=next_available_index: continue
        atr=float(df.atr.iloc[i])
        if not np.isfinite(atr) or atr<=0: continue
        entry=float(df.Open.iloc[i+1])
        risk=float(stop_dist(i,atr))
        if not np.isfinite(risk) or risk<=0: continue
        sign=1 if side=="BUY" else -1
        stop=entry-sign*risk
        target=entry+sign*target_r*risk
        end=min(len(df)-1,i+1+max_bars)
        exit_px=None; reason="TIME"; exit_i=end
        for j in range(i+1,end+1):
            hi,lo=float(df.High.iloc[j]),float(df.Low.iloc[j])
            stop_hit=(lo<=stop if sign==1 else hi>=stop)
            target_hit=(hi>=target if sign==1 else lo<=target)
            if stop_hit:
                exit_px=stop; reason="SL"; exit_i=j; break
            if target_hit:
                exit_px=target; reason="TP"; exit_i=j; break
            if exit_signals and exit_signals(j,side):
                exit_px=float(df.Open.iloc[min(j+1,len(df)-1)]); reason="RULE"; exit_i=min(j+1,len(df)-1); break
        if exit_px is None: exit_px=float(df.Close.iloc[exit_i])
        gross=sign*(exit_px-entry)
        cost=float(spread)+2*float(slippage)
        net=gross-cost
        trades.append({"side":side,"entry_time":idx[i+1].isoformat(),"exit_time":idx[exit_i].isoformat(),
                       "entry":entry,"exit":exit_px,"reason":reason,"gross":gross,"cost":cost,
                       "net":net,"R":net/risk})
        next_available_index=exit_i
    return trades

def stats(trades):
    vals=np.array([t["R"] for t in trades],dtype=float)
    if not len(vals):
        return {"trades":0,"wins":0,"losses":0,"win_rate":None,"PF":None,"expectancy_R":None,"net_R":0,"max_DD_R":0}
    wins=vals[vals>0]; losses=vals[vals<0]
    eq=np.r_[0,np.cumsum(vals)]
    peak=np.maximum.accumulate(eq)
    return {"trades":len(vals),"wins":int((vals>0).sum()),"losses":int((vals<0).sum()),
            "win_rate":round(float((vals>0).mean()),4),
            "PF":round(float(wins.sum()/-losses.sum()),3) if len(losses) else None,
            "expectancy_R":round(float(vals.mean()),3),"net_R":round(float(vals.sum()),3),
            "max_DD_R":round(float((peak-eq).max()),3)}

def rsi_entries(d, low=10, high=90):
    out=[]
    for i in range(201,len(d)-1):
        r=float(d.rsi2.iloc[i]); c=float(d.Close.iloc[i]); e=float(d.ema200.iloc[i])
        if not np.isfinite(r+e): continue
        prev=float(d.rsi2.iloc[i-1])
        if c>e and prev>=low and r<low: out.append((i,"BUY"))
        elif c<e and prev<=high and r>high: out.append((i,"SELL"))
    return out

def keltner_entries(d):
    out=[]
    for i in range(201,len(d)-1):
        if not bool(d["squeeze_on"].iloc[max(0,i-5):i].any()): continue
        c=float(d.Close.iloc[i]); p=float(d.Close.iloc[i-1])
        up=float(d.kelup.iloc[i]); dn=float(d.keldn.iloc[i])
        if c>up and p<=float(d.kelup.iloc[i-1]) and c>float(d.ema50.iloc[i])>float(d.ema200.iloc[i]):
            out.append((i,"BUY"))
        elif c<dn and p>=float(d.keldn.iloc[i-1]) and c<float(d.ema50.iloc[i])<float(d.ema200.iloc[i]):
            out.append((i,"SELL"))
    return out

def gap_go_entries(d):
    # NY opening gap >= 0.20 prior ATR; 15-minute opening range; first close break in gap direction.
    ny=d.index.tz_convert("America/New_York")
    day=pd.Series(ny.date,index=d.index)
    out=[]
    days=list(dict.fromkeys(day.tolist()))
    prev_close=None
    for dayval in days:
        ix=np.flatnonzero(day.values==dayval)
        if not len(ix): continue
        times=ny[ix]
        op=np.array([x.hour*60+x.minute for x in times])
        sess=ix[(op>=570)&(op<960)]
        if not len(sess): continue
        first=sess[op[(op>=570)&(op<960)]==570]
        if not len(first): 
            prev_close=float(d.Close.iloc[sess[-1]])
            continue
        first_i=int(first[0])
        if prev_close is None:
            prev_close=float(d.Close.iloc[sess[-1]])
            continue
        atr=float(d.atr.iloc[first_i])
        gap=float(d.Open.iloc[first_i])-prev_close
        if not np.isfinite(atr) or atr<=0 or abs(gap)<0.20*atr:
            prev_close=float(d.Close.iloc[sess[-1]])
            continue
        side="BUY" if gap>0 else "SELL"
        opening=sess[(op[(op>=570)&(op<960)]>=570)&(op[(op>=570)&(op<960)]<585)]
        if len(opening)<2:
            prev_close=float(d.Close.iloc[sess[-1]])
            continue
        rh=float(d.High.iloc[opening].max()); rl=float(d.Low.iloc[opening].min())
        for j in sess:
            if j<=opening[-1] or j+1>=len(d): continue
            c=float(d.Close.iloc[j])
            if (side=="BUY" and c>rh) or (side=="SELL" and c<rl):
                out.append((int(j),side)); break
        prev_close=float(d.Close.iloc[sess[-1]])
    return out

def run_one(name,raw,tf,spread,slip):
    d=indicators(raw)
    if len(d)<250: raise RuntimeError(f"{name}: only {len(d)} candles")
    print(f"\n{name} | {tf} | source={raw.attrs.get('source','TwelveData XAU/USD' if name=='XAUUSD' else 'FXEmpire/OANDA NAS100/USD')}")
    print(f"candles={len(d)} | {d.index[0]} -> {d.index[-1]} | spread_assumption={spread} | slippage_per_side={slip}")
    specs=[]
    if name=="XAUUSD":
        entries=keltner_entries(d)
        t=simulate(d,entries,lambda i,a:1.5*a,2.0,48,spread,slip,label="Keltner")
        specs.append(("Keltner squeeze breakout (EMA50/200, SL=1.5ATR, TP=2R, max 48 bars)",t))
        entries=rsi_entries(d,10,90)
        exitfn=lambda j,s: (float(d.rsi2.iloc[j])>=50 if s=="BUY" else float(d.rsi2.iloc[j])<=50)
        t=simulate(d,entries,lambda i,a:2*a,2.0,96,spread,slip,exitfn)
        specs.append(("RSI(2) 10/90 + EMA200 filter (SL=2ATR, RSI exit=50, max 96 bars)",t))
    else:
        entries=rsi_entries(d,10,90)
        exitfn=lambda j,s: (float(d.rsi2.iloc[j])>=50 if s=="BUY" else float(d.rsi2.iloc[j])<=50)
        t=simulate(d,entries,lambda i,a:2*a,2.0,96,spread,slip,exitfn)
        specs.append(("RSI(2) 10/90 + EMA200 filter (SL=2ATR, RSI exit=50, max 96 bars)",t))
        entries=gap_go_entries(d)
        t=simulate(d,entries,lambda i,a:a,2.0,48,spread,slip)
        specs.append(("Gap-and-Go (gap>=0.20ATR, 15m opening range break, SL=1ATR, TP=2R)",t))
    result={}
    for label,trades in specs:
        st=stats(trades); result[label]={"stats":st,"sample_trades":trades[-10:]}
        print(label)
        print(json.dumps(st,ensure_ascii=False))
    return {"candles":len(d),"start":d.index[0].isoformat(),"end":d.index[-1].isoformat(),"strategies":result}

def main():
    gold=gold_data()
    nas=nas_data()
    results={
      "XAUUSD_M15":run_one("XAUUSD",gold,"M15",spread=0.60,slip=0.10),
      "NAS100_M5":run_one("NAS100",nas,"M5",spread=1.00,slip=0.50),
    }
    with open("strategy_research_gold_nasdaq.json","w",encoding="utf-8") as f: json.dump(results,f,ensure_ascii=False,indent=2)
    with open("strategy_research_gold_nasdaq.txt","w",encoding="utf-8") as f: f.write(json.dumps(results,ensure_ascii=False,indent=2))
    print("\nREAD ONLY. Costs are explicit assumptions, not verified broker quotes. No Telegram/live-state changes.")
    print("WARNING: results with fewer than 100 trades are exploratory only; fewer than 300 are not acceptance-grade.")

if __name__=="__main__":
    main()
