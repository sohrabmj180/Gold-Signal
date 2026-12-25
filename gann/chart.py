"""Shadow-only Gann chart renderer. Creates a PNG; never sends it anywhere."""
from __future__ import annotations

import os
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import Rectangle
import pandas as pd

STEP = pd.Timedelta(minutes=5)


def _candles(ax, df):
    d = df.tail(240)

    if d.empty:
        return d

    x = mdates.date2num(d.index.to_pydatetime())
    width = (5 / (24 * 60)) * 0.68

    for xi, (_, r) in zip(x, d.iterrows()):
        o, h, l, c = map(
            float,
            (r.Open, r.High, r.Low, r.Close)
        )

        up = c >= o
        color = "#16a34a" if up else "#dc2626"

        ax.vlines(
            xi, l, h,
            color=color,
            linewidth=0.8,
            alpha=0.9,
            zorder=3
        )

        bottom = min(o, c)
        height = max(abs(c - o), 1e-6)

        ax.add_patch(
            Rectangle(
                (xi - width / 2, bottom),
                width,
                height,
                facecolor=color,
                edgecolor=color,
                linewidth=0.6,
                alpha=0.85,
                zorder=4
            )
        )

    return d


def render(
    path,
    symbol,
    m5,
    fan=None,
    anchors=None,
    trades=None,
    active_setups=None,
    generated_at=None
):
    """
    Render recent 5M candles, all 8 fan rays,
    horizontal levels and trade state.
    """

    trades = trades or []
    active_setups = active_setups or []

    d = (
        m5.tail(240).copy()
        if m5 is not None
        else pd.DataFrame()
    )

    fig, ax = plt.subplots(
        figsize=(16, 9),
        dpi=150
    )

    fig.patch.set_facecolor("#0b1220")
    ax.set_facecolor("#111827")

    for spine in ax.spines.values():
        spine.set_color("#475569")

    ax.tick_params(
        colors="#cbd5e1",
        labelsize=8
    )

    ax.grid(
        True,
        color="#334155",
        alpha=0.35,
        linewidth=0.6
    )

    if len(d):
        _candles(ax, d)

        x0 = d.index[0]
        x1 = d.index[-1] + STEP

        ax.set_xlim(
            mdates.date2num(x0.to_pydatetime()),
            mdates.date2num(x1.to_pydatetime())
        )

        ax.xaxis_date()

        ax.xaxis.set_major_formatter(
            mdates.DateFormatter(
                "%m-%d\n%H:%M",
                tz=d.index.tz
            )
        )

    else:
        x0 = x1 = pd.Timestamp.now(tz="UTC")

        ax.text(
            0.5,
            0.5,
            "No 5M candles available",
            color="white",
            ha="center",
            transform=ax.transAxes
        )

    # Draw both Gann fans and their horizontal levels.
    if fan is not None and len(d):

        xx = d.index

        palette = {
            "up": "#22c55e",
            "down": "#f97316"
        }

        for side, label in fan.lines():

            yy = [
                fan.line_price(side, label, t)
                for t in xx
            ]

            ax.plot(
                mdates.date2num(xx.to_pydatetime()),
                yy,
                color=palette[side],
                linewidth=(
                    1.0 if label != "1/1" else 1.8
                ),
                alpha=0.72,
                linestyle=(
                    "--" if label != "1/1" else "-"
                ),
                label=(
                    f"Fan "
                    f"{'1' if side == 'up' else '2'} "
                    f"{label}"
                ),
                zorder=1
            )

        # Horizontal equilibrium levels.
        for i, lv in enumerate(
            fan.sorted_levels(),
            1
        ):

            ax.axhline(
                lv.price,
                color="#38bdf8",
                linewidth=0.95,
                alpha=0.75,
                linestyle=":",
                zorder=1
            )

            ax.text(
                0.995,
                lv.price,
                f" {','.join(lv.origins)} {lv.price:.3f}",
                transform=ax.get_yaxis_transform(),
                color="#7dd3fc",
                fontsize=7,
                va="center",
                ha="right",
                clip_on=True
            )

        # Anchor points.
        ax.scatter(
            [
                mdates.date2num(
                    fan.T0.to_pydatetime()
                )
            ],
            [fan.L],
            color="#22c55e",
            s=35,
            zorder=6
        )

        ax.scatter(
            [
                mdates.date2num(
                    fan.T0.to_pydatetime()
                )
            ],
            [fan.H],
            color="#f97316",
            s=35,
            zorder=6
        )

        ax.text(
            0.01,
            0.98,
            (
                f"T0 {fan.T0:%Y-%m-%d %H:%M} UTC | "
                f"T1 {fan.T1:%Y-%m-%d %H:%M} UTC\n"
                f"Low {fan.L:.4f} | "
                f"High {fan.H:.4f}"
            ),
            transform=ax.transAxes,
            color="#e2e8f0",
            fontsize=8,
            va="top",
            bbox={
                "facecolor": "#0f172a",
                "edgecolor": "#475569",
                "alpha": 0.9
            }
        )

    else:

        ax.text(
            0.5,
            0.95,
            "NO VALID ANCHORS — FAN / LEVELS NOT DRAWN",
            transform=ax.transAxes,
            color="#fca5a5",
            ha="center",
            va="top",
            fontsize=11,
            bbox={
                "facecolor": "#450a0a",
                "edgecolor": "#ef4444",
                "alpha": 0.85
            }
        )

    # Open and pending trades.
    trade_lines = []

    for tr in trades:

        state = tr.get("state", "")
        side = tr.get("side", "")
        tid = tr.get("id", "?")

        entry = tr.get("entry")

        if entry is None:

            entry = tr.get("ref_price")

            if entry is not None:
                trade_lines.append(
                    (
                        entry,
                        f"Trade {tid} pending entry/ref",
                        "#eab308",
                        "--"
                    )
                )

        else:

            trade_lines.append(
                (
                    entry,
                    f"Trade {tid} ENTRY ({side})",
                    "#f8fafc",
                    "-"
                )
            )

            sl = tr.get(
                "sl_now",
                tr.get("sl")
            )

            if sl is not None:
                trade_lines.append(
                    (
                        sl,
                        f"Trade {tid} SL ({state})",
                        "#ef4444",
                        "-"
                    )
                )

            for k, tp in enumerate(
                tr.get("tps") or [],
                1
            ):

                status = (
                    "HIT"
                    if k <= int(tr.get("tp_hit", 0))
                    else "WAIT"
                )

                trade_lines.append(
                    (
                        tp,
                        f"Trade {tid} TP{k} {status}",
                        (
                            "#a3e635"
                            if status == "HIT"
                            else "#84cc16"
                        ),
                        "-"
                    )
                )

        if (
            entry is None
            and tr.get("sl") is not None
        ):

            trade_lines.append(
                (
                    tr["sl"],
                    f"Trade {tid} structural SL (pending)",
                    "#ef4444",
                    "--"
                )
            )

    for price, label, color, style in trade_lines:

        ax.axhline(
            float(price),
            color=color,
            linewidth=1.25,
            linestyle=style,
            alpha=0.95,
            zorder=5,
            label=label
        )

    # Trade and setup status panel.
    lines = []

    for tr in trades:

        if tr.get("entry") is None:

            lines.append(
                f"#{tr.get('id')} "
                f"{tr.get('type')} "
                f"{tr.get('side')} | "
                f"WAITING_FOR_ENTRY | next 5M open"
            )

        else:

            lines.append(
                f"#{tr.get('id')} "
                f"{tr.get('side')} | "
                f"{tr.get('state')} | "
                f"TP{tr.get('tp_hit', 0)}/4 | "
                f"{tr.get('realized_r', 0):+.2f}R"
            )

    for s in active_setups[:5]:

        lines.append(
            f"Setup #{s.get('id')} "
            f"{s.get('type')} "
            f"{s.get('side')} | "
            f"{s.get('state')} | "
            f"{s.get('target')}"
        )

    if not lines:
        lines.append(
            "No open trade / active setup"
        )

    ax.text(
        0.01,
        0.02,
        "TRADE STATUS\n" + "\n".join(lines),
        transform=ax.transAxes,
        color="#e2e8f0",
        fontsize=8,
        va="bottom",
        ha="left",
        bbox={
            "facecolor": "#0f172a",
            "edgecolor": "#475569",
            "alpha": 0.93
        }
    )

    title_time = (
        pd.Timestamp(generated_at)
        if generated_at is not None
        else pd.Timestamp.now(tz="UTC")
    )

    ax.set_title(
        (
            f"ZMAX | GANN DUAL FAN | {symbol} | "
            f"SHADOW ONLY | "
            f"{title_time:%Y-%m-%d %H:%M} UTC"
        ),
        color="#f8fafc",
        fontsize=14,
        weight="bold",
        pad=14
    )

    ax.set_ylabel(
        "Price",
        color="#cbd5e1"
    )

    ax.set_xlabel(
        "Candle time (UTC)",
        color="#cbd5e1"
    )

    handles, labels = (
        ax.get_legend_handles_labels()
    )

    if handles:

        unique = {}

        for h, lab in zip(handles, labels):

            if lab and lab not in unique:
                unique[lab] = h

        ax.legend(
            unique.values(),
            unique.keys(),
            loc="upper left",
            bbox_to_anchor=(0.01, 0.87),
            fontsize=6.5,
            ncol=3,
            facecolor="#0f172a",
            edgecolor="#475569",
            labelcolor="#e2e8f0"
        )

    fig.tight_layout()

    os.makedirs(
        os.path.dirname(path) or ".",
        exist_ok=True
    )

    fig.savefig(
        path,
        facecolor=fig.get_facecolor(),
        bbox_inches="tight"
    )

    plt.close(fig)

    return path
