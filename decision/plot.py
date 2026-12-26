#!/usr/bin/env python3
"""
Chart the decision economics: value per lead, and the dollar cost of the mix shift.

Left: value per lead by segment, the number that makes the mix shift a money
problem. Right: the Q2 cohort's eventual revenue at its actual mix against the
same volume held at Q1's mix, with the gap labeled.

Run:  python -m decision.plot   (writes findings/decision.png)
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from decision.economics import economics

ROOT = Path(__file__).resolve().parent.parent
COLORS = {"Enterprise": "#2563eb", "Mid-Market": "#0891b2", "SMB": "#64748b"}


def _money(x):
    return f"${x/1e6:.1f}M" if abs(x) >= 1e6 else f"${x:,.0f}"


def main():
    e = economics()
    vpl = e["value_per_lead"]
    mix = e["mix_cost"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.8))

    segs = [s for s in ("Enterprise", "Mid-Market", "SMB") if s in vpl]
    vals = [vpl[s] for s in segs]
    bars = ax1.bar(segs, vals, color=[COLORS[s] for s in segs])
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width() / 2, v, f"${v:,.0f}", ha="center", va="bottom", fontsize=10)
    ratio = vpl.get("Enterprise", 0) / vpl.get("SMB", 1)
    ax1.set_title(f"A lead is not a lead: value per lead ({ratio:.0f}x Enterprise over SMB)")
    ax1.set_ylabel("expected bookings per lead")
    ax1.set_ylim(0, max(vals) * 1.18)
    ax1.grid(alpha=0.2, axis="y")

    labels = ["Actual Q2 mix", "Held at Q1 mix"]
    totals = [mix["q2_cohort_revenue_actual_mix"], mix["q2_cohort_revenue_held_at_q1_mix"]]
    bars2 = ax2.bar(labels, totals, color=["#64748b", "#2563eb"])
    for b, v in zip(bars2, totals):
        ax2.text(b.get_x() + b.get_width() / 2, v, _money(v), ha="center", va="bottom", fontsize=10)
    gap = mix["cost_of_the_shift"]
    ax2.annotate(
        f"cost of the shift\n{_money(gap)}",
        xy=(1, totals[1]), xytext=(0.5, max(totals) * 1.02),
        ha="center", fontsize=11, color="#b91c1c",
    )
    ax2.set_title("The Q2 mix shift, priced")
    ax2.set_ylabel("Q2 cohort eventual bookings")
    ax2.set_ylim(0, max(totals) * 1.22)
    ax2.grid(alpha=0.2, axis="y")

    fig.tight_layout()
    (ROOT / "findings").mkdir(exist_ok=True)
    out = ROOT / "findings" / "decision.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
