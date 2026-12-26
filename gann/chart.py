"""Gann chart pictures (dark theme, like the other bot charts).  plan() decides WHAT is drawn (plain data, testable); render() draws it.
Shown: the last 5M candles, BOTH fans (all 8 angular lines), the horizontal levels (the equilibrium level highlighted), the two anchors,
the entry, the stop and the four targets (a target that was hit is marked).  Used for the signal, every target and the stop message."""
import os
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

STEP = pd.Timedelta(minutes=5)
KIND_TITLE = {"SIGNAL": "SIGNAL", "TP1": "TP1 HIT", "TP2": "TP2 HIT", "TP3": "TP3 HIT", "TP4": "FULL TP", "STOP_LOSS": "STOP LOSS"}

def plan(df5, fan, trade, kind, window=150):
    """df5 = the 5M candles up to the moment of the message (closed). Returns everything the picture shows."""
    d = df5.iloc[-window:]
    t0, t1 = d.index[0], d.index[-1] + STEP
    t = trade
    hit = {"SIGNAL": 0, "TP1": 1, "TP2": 2, "TP3": 3, "TP4": 4}.get(kind, t["tp_hit"])
    sgn = -1 if t["side"] == "SELL" else 1
    entry = t["entry"] if t["entry"] else t["ref_price"]
    risk = t["risk"] if t["risk"] else abs(t["ref_price"] - t["sl"])
    tps = t["tps"] if t["tps"] else [entry + sgn * k * risk for k in (1, 2, 3, 4)]
    return {
        "title": f"Gann Dual Fan | {t['symbol']} | {t['side']} {t['type'].title()} | {KIND_TITLE[kind]}",
        "side": t["side"], "kind": kind, "t0": t0, "t1": t1,
        "lines": [{"fan": f, "label": lab, "name": f"F{1 if f == 'up' else 2} {lab}", "p0": fan.line_price(f, lab, t0), "p1": fan.line_price(f, lab, t1)}
                  for f, lab in fan.lines()],
        "levels": [{"name": "+".join(lv.origins), "price": lv.price, "equilibrium": {"A4", "B4"} <= set(lv.origins)} for lv in fan.sorted_levels()],
        "anchors": {"high": fan.H, "low": fan.L},
        "entry": {"price": entry, "confirmed": bool(t["entry"]), "time": t["open_time"]},
        "sl": t["sl"], "tps": [{"k": k, "price": p, "hit": k <= hit} for k, p in enumerate(tps, 1)],
        "candles": len(d)}

def render(pl, df5, path, window=150):
    d = df5.iloc[-window:]
    n, bg, grid = len(d), "#0b1620", "#2a3a46"
    ys = [float(d["Low"].min()), float(d["High"].max()), pl["entry"]["price"], pl["sl"]] + [x["price"] for x in pl["tps"]]
    pad = (max(ys) - min(ys)) * 0.08
    lo, hi = min(ys) - pad, max(ys) + pad
    fig, ax = plt.subplots(figsize=(8, 5.4), dpi=130)
    fig.patch.set_facecolor(bg); ax.set_facecolor(bg)
    for x, (_, r) in enumerate(d.iterrows()):
        col = "#26a69a" if r["Close"] >= r["Open"] else "#ef5350"
        ax.vlines(x, r["Low"], r["High"], color=col, linewidth=0.9)
        ax.vlines(x, r["Open"], r["Close"], color=col, linewidth=2.6)
    X1 = n + 16
    for ln in pl["lines"]:                                                       # all 8 angular lines of both fans
        c = "#5bc0de" if ln["fan"] == "up" else "#f0a04b"
        thick = ln["label"] == "1/1"
        ax.plot([0, n], [ln["p0"], ln["p1"]], color=c, linewidth=1.3 if thick else 0.7, alpha=0.9 if thick else 0.55)
        if lo <= ln["p1"] <= hi:
            ax.text(n + 0.4, ln["p1"], ln["name"], color=c, fontsize=5.5, va="center")
    for lv in pl["levels"]:
        if lo <= lv["price"] <= hi:
            eq = lv["equilibrium"]
            ax.axhline(lv["price"], color="#f0e04b" if eq else "#c06bd8", linestyle="-" if eq else "--", linewidth=1.3 if eq else 0.7, alpha=0.9)
            ax.text(0, lv["price"], f" {lv['name']}{' (equilibrium)' if eq else ''} {lv['price']:.2f}", color="#f0e04b" if eq else "#c06bd8", fontsize=5.5, va="bottom")
    side_col = "#26a69a" if pl["side"] == "BUY" else "#ef5350"
    ax.plot([0, X1], [pl["entry"]["price"]] * 2, color="#4c8dff", linewidth=1.4)
    ax.text(X1, pl["entry"]["price"], f"Entry {pl['entry']['price']:.2f}" + ("" if pl["entry"]["confirmed"] else " (next open)"), color="#4c8dff", fontsize=7, ha="right", va="bottom")
    ax.plot([0, X1], [pl["sl"]] * 2, color="#ef5350", linewidth=1.2, linestyle="--")
    ax.text(X1, pl["sl"], f"SL {pl['sl']:.2f}", color="#ef5350", fontsize=7, ha="right", va="bottom")
    for tp in pl["tps"]:
        ax.plot([0, X1], [tp["price"]] * 2, color="#26a69a", linewidth=1.6 if tp["hit"] else 0.8, linestyle="-" if tp["hit"] else "--")
        ax.text(X1, tp["price"], f"TP{tp['k']} {tp['price']:.2f}" + (" ✔" if tp["hit"] else ""), color="#26a69a", fontsize=7, ha="right", va="bottom")
    ax.text(0.01, 0.015, f"anchors: high {pl['anchors']['high']:.2f}  low {pl['anchors']['low']:.2f}", transform=ax.transAxes, color="#9fb3c8", fontsize=6.5)
    ax.set_ylim(lo, hi); ax.set_xlim(-1, X1 + 1)
    ax.set_title(pl["title"], fontsize=10, color=side_col, loc="left", fontweight="bold")
    ax.grid(color=grid, alpha=0.25, linewidth=0.5)
    for sp in ax.spines.values():
        sp.set_color(grid)
    ax.set_xticks([]); ax.yaxis.tick_right(); ax.tick_params(axis="y", colors="#c9d1d9", labelsize=7)
    fig.tight_layout(); fig.savefig(path, facecolor=bg); plt.close(fig)
    return path

def prune(folder, keep=30):
    """Keep only the newest pictures so the repository stays small."""
    try:
        files = sorted((os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".png")), key=os.path.getmtime)
    except FileNotFoundError:
        return
    for f in files[:-keep]:
        os.remove(f)
