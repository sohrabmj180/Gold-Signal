"""Read-only A2 backtest for FX, metals and crypto using FXEmpire/OANDA M5 candles."""
import json, traceback, datetime as dt
import pandas as pd
import config as C
import strategy as S
import liq
from brent_feed import fetch_oanda_cfd_ohlc

PAIRS = {
 "eurusd":{"name":"EURUSD","instrument":"EUR/USD","pip":0.0001,"decimals":5,"spread":1.5},
 "usdjpy":{"name":"USDJPY","instrument":"USD/JPY","pip":0.01,"decimals":3,"spread":1.8},
 "gbpusd":{"name":"GBPUSD","instrument":"GBP/USD","pip":0.0001,"decimals":5,"spread":2.0},
 "xagusd":{"name":"XAGUSD","instrument":"XAG/USD","pip":0.01,"decimals":3,"spread":3.0},
 "btcusd":{"name":"BTCUSD","instrument":"BTC/USD","pip":10.0,"decimals":2,"spread":3.0},
}
SL_PIPS, TP_PIPS, N_TP, LIMIT = 60, 120, 2, 800

def backtest(key):
 p=PAIRS[key]
 raw=fetch_oanda_cfd_ohlc(p["instrument"],"5M",limit=LIMIT)
 C.MIN_CANDLES=250; C.MAX_LAG_CANDLES=3; C.SPREAD_USD=0.0
 C.PRICE_DECIMALS=p["decimals"]; C.LIQ_PIP_USD=p["pip"]
 C.LIQ_SL_PIPS=SL_PIPS; C.LIQ_TP_PIPS=TP_PIPS; C.LIQ_N_TP=N_TP
 C.LIQ_ACTIVE_MAX=288; C.LIQ_SILENT_AFTER_TP=1; C.LIQ_PENDING_MAX=288
 C.LIQ_ORDER_OFFSET_USD=0.0
 S.TF=pd.Timedelta(minutes=5)
 prep=S.prepare(raw,now_utc=raw.index[-1]+S.TF)
 if not prep["ok"]: raise RuntimeError("prepare failed: "+str(prep["reason"]))
 df=prep["df"]; active=[]; trades=[]; expired_unresolved=0; last_sig={"BUY":None,"SELL":None}; last_sl={"BUY":None,"SELL":None}; sid=1
 for i in range(len(df)):
  ts,row=df.index[i],df.iloc[i]
  for sig in list(active):
   events=liq.track(sig,ts,float(row["High"]),float(row["Low"]))
   if sig["status"]!="ACTIVE": active.remove(sig)
   if sig["status"]=="SL": last_sl[sig["side"]]=ts+S.TF
   if sig["status"] in ("SL","TP4","ENDED","EXPIRED"):
    if sig["status"]=="EXPIRED" and sig["tp_hit"]==0:
     expired_unresolved+=1
    else:
     gross=-1.0 if sig["status"]=="SL" else 3.0 if sig["tp_hit"]>=2 else 1.0
     trades.append({"id":sig["id"],"side":sig["side"],"status":sig["status"],"tp_hit":sig["tp_hit"],"gross_R":gross})
  ctx={"open":{s:any(x["side"]==s and x["status"]=="ACTIVE" for x in active) for s in ("BUY","SELL")},
       "last_signal_time":{k:None if v is None else pd.Timestamp(v) for k,v in last_sig.items()},
       "last_sl_time":{k:None if v is None else pd.Timestamp(v) for k,v in last_sl.items()}}
  res=S.evaluate_at(df,i,ctx,None)
  if res["status"]!="SIGNAL": continue
  side=res["side"]; last_sig[side]=res["time_utc"]; sign=1 if side=="SELL" else -1
  entry=float(res["entry"]); sl=entry+sign*SL_PIPS*p["pip"]
  tps=[entry-sign*TP_PIPS*(j+1)*p["pip"] for j in range(N_TP)]
  active.append({"id":sid,"side":side,"order":round(entry,p["decimals"]),"sl":round(sl,p["decimals"]),
   "tps":[round(x,p["decimals"]) for x in tps],"created":res["time_utc"],"status":"ACTIVE",
   "tp_hit":0,"entry_time":ts.isoformat(),"close_time":None,"age":0})
  sid+=1
 cost=p["spread"]/SL_PIPS
 closed=[dict(t,net_R=round(t["gross_R"]-cost,4)) for t in trades]
 wins=[x for x in closed if x["net_R"]>0]; losses=[x for x in closed if x["net_R"]<0]
 gp=sum(x["net_R"] for x in wins); gl=abs(sum(x["net_R"] for x in losses))
 pf=gp/gl if gl else (999.0 if gp else None)
 eq=peak=dd=0.0
 for t in closed:
  eq+=t["net_R"]; peak=max(peak,eq); dd=max(dd,peak-eq)
 return {"pair":p["name"],"source":"FXEmpire/OANDA","timeframe":"M5","candles":len(df),
  "from_utc":df.index[0].isoformat(),"to_utc":df.index[-1].isoformat(),
  "last_close":round(float(df["Close"].iloc[-1]),p["decimals"]),
  "spread_cost_assumption_pips_round_trip":p["spread"],"spread_cost_assumption_price_units":round(p["spread"]*p["pip"],p["decimals"]),"SL_pips":SL_PIPS,"TP1_pips":TP_PIPS,"TP2_pips":240,
  "closed_trades":len(closed),"wins":len(wins),"losses":len(losses),
  "win_rate_pct":round(100*len(wins)/len(closed),2) if closed else 0,
  "profit_factor_net":round(pf,3) if pf is not None else None,
  "expectancy_net_R":round(sum(x["net_R"] for x in closed)/len(closed),4) if closed else None,
  "net_R":round(sum(x["net_R"] for x in closed),4),"max_drawdown_R":round(dd,4),
  "expired_unresolved":expired_unresolved,"still_open":len(active),"trade_details":closed}

def main():
 report={"created_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
  "method":"A2 EMA pullback; 800 or fewer closed M5 candles; per-instrument pip scale; 60-pip SL, 120/240-pip TP; conservative same-candle SL priority; assumed round-trip spread deducted once; 50% size at TP1 and 50% at TP2; no Telegram or live state changes.",
  "results":[],"errors":[]}
 for key in PAIRS:
  try:
   result=backtest(key); report["results"].append(result)
   print("FX_BACKTEST_RESULT "+json.dumps(result,ensure_ascii=False))
  except Exception as e:
   err={"pair":PAIRS[key]["name"],"error":repr(e),"trace":traceback.format_exc()[-1000:]}
   report["errors"].append(err); print("FX_BACKTEST_ERROR "+json.dumps(err,ensure_ascii=False))
 with open("forex_backtest_results.json","w",encoding="utf-8") as f: json.dump(report,f,ensure_ascii=False,indent=2)
 if report["errors"]: raise SystemExit(1)

if __name__=="__main__": main()
