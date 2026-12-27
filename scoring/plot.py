#!/usr/bin/env python3
"""
Two panels for the lead-scoring layer:
  left  - expected value per lead by model decile (where the money concentrates)
  right - what the model says moves win odds (readable coefficients as odds ratios)

Run:  python -m scoring.plot
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from scoring.propensity import score

ROOT = Path(__file__).resolve().parent.parent
BLUE, GRAY, RED = "#2563eb", "#64748b", "#b91c1c"


def _money(v: float) -> str:
    v = float(v)
    if abs(v) >= 1e6:
        return f"${v / 1e6:.1f}M"
    if abs(v) >= 1e3:
        return f"${v / 1e3:.1f}K"
    return f"${v:,.0f}"


def main():
    rep = score()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))

    # Left: mean expected value per lead by decile, log scale for the 90x spread.
    dec = sorted(rep["decile_table"], key=lambda r: r["decile"])
    x = [r["decile"] for r in dec]
    ev = [r["mean_exp_value"] for r in dec]
    ax1.bar(x, ev, color=[BLUE if d <= 2 else GRAY for d in x])
    ax1.set_yscale("log")
    ax1.set_xticks(x)
    ax1.set_xlabel("model decile (1 = highest expected value)")
    ax1.set_ylabel("expected value per lead (log)")
    ax1.set_title("Where the next sourcing dollar pays off")
    ax1.text(1, ev[0], _money(ev[0]), ha="center", va="bottom", fontsize=10, color=BLUE)
    ax1.text(10, ev[-1], _money(ev[-1]), ha="center", va="bottom", fontsize=10, color=GRAY)
    share = rep["expected_value_per_lead"]["share_of_value_in_top_20_pct"]
    ax1.annotate(f"top 20% of leads hold {share:.0%} of expected value",
                 xy=(0.5, 0.94), xycoords="axes fraction", ha="left", fontsize=10, color="#334155")

    # Right: odds ratios. Bars grow from 1.0; above raises win odds, below lowers.
    mv = rep["what_moves_win_odds"]
    items = mv["raises_win_odds_most"][:5] + mv["lowers_win_odds_most"][:5]
    items = sorted({i["feature"]: i["odds_ratio"] for i in items}.items(), key=lambda kv: kv[1])
    labels = [k for k, _ in items]
    vals = [v for _, v in items]
    ypos = range(len(items))
    ax2.barh(list(ypos), [v - 1 for v in vals], left=1.0,
             color=[BLUE if v >= 1 else RED for v in vals])
    ax2.axvline(1.0, color="#334155", lw=1)
    ax2.set_yticks(list(ypos))
    ax2.set_yticklabels(labels, fontsize=9)
    ax2.set_xlabel("odds ratio (1.0 = no effect on win odds)")
    ax2.set_title("What the model says moves win odds")
    for y, v in zip(ypos, vals):
        ax2.text(v, y, f" {v:.2f}", va="center",
                 ha="left" if v >= 1 else "right", fontsize=9)

    q = rep["ranking_quality"]
    fig.suptitle(
        f"Per-lead scoring: AUC {q['auc_full_model']} vs {q['auc_segment_only']} segment-only  |  "
        f"top-vs-bottom decile {rep['expected_value_per_lead']['top_over_bottom']}x",
        fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    out = ROOT / "findings" / "scoring.png"
    out.parent.mkdir(exist_ok=True)
    fig.savefig(out, dpi=130)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
