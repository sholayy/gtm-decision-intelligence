#!/usr/bin/env python3
"""
Chart the maturation forecast so the result is visible, not just JSON.

Left: how each segment's wins arrive over time (the Q1 maturation curve). SMB
matures fast, Enterprise slow, which is why one fixed window cannot fit all three.
Right: the Q2 backtest. What the cohort had booked by June 30, what the curve
forecast as the final number, and what actually happened once every deal closed.

Run:  python -m forecast.plot   (writes findings/forecast.png)
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from forecast.maturation import Q1, SEGMENTS, _load, backtest, maturation_curve

ROOT = Path(__file__).resolve().parent.parent
COLORS = {"Enterprise": "#2563eb", "Mid-Market": "#0891b2", "SMB": "#64748b"}


def main():
    df = _load()
    train = df[df["cohort"] == Q1]
    report = backtest()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.6))

    for seg in SEGMENTS:
        curve = maturation_curve(train, seg)
        if len(curve) == 0:
            continue
        xs = np.arange(0, int(curve.max()) + 1)
        ys = np.searchsorted(curve, xs, side="right") / len(curve)
        ax1.plot(xs, ys, label=seg, color=COLORS[seg], lw=2)
    ax1.set_title("How a cohort's wins arrive (Q1 maturation curve)")
    ax1.set_xlabel("days since lead created")
    ax1.set_ylabel("share of the cohort's wins closed")
    ax1.set_ylim(0, 1)
    ax1.legend(frameon=False)
    ax1.grid(alpha=0.2)

    rows = report["by_segment"]
    labels = [r["segment"] for r in rows]
    x = np.arange(len(labels))
    w = 0.26
    ax2.bar(x - w, [r["observed_conv_at_as_of_pct"] for r in rows], w, label="observed at Jun 30", color="#cbd5e1")
    ax2.bar(x, [r["forecast_final_conv_pct"] for r in rows], w, label="forecast", color="#2563eb")
    ax2.bar(x + w, [r["realized_final_conv_pct"] for r in rows], w, label="actual (final)", color="#16a34a")
    ax2.set_title("Q2 conversion: forecast from Jun 30 vs actual")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    ax2.set_ylabel("lead-to-won conversion %")
    ax2.legend(frameon=False)
    ax2.grid(alpha=0.2, axis="y")

    fig.tight_layout()
    (ROOT / "findings").mkdir(exist_ok=True)
    out = ROOT / "findings" / "forecast.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
