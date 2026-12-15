"""Permutation nulls drawn as rows (Figures 3 and 4): one row per null model, rows in blocks."""
import numpy as np
from matplotlib.axes import Axes
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from typing import Callable

from __plot import TICK_SIZE, NOTE_SIZE
from .constant import INK, RED, SLATE, REFERENCE
from .__style import numberText, transparent

FILL_ALPHA = 0.28
# Line widths (pt) and marker size for size "D"
EDGE, INTERVAL, OBSERVED, ZERO, SEPARATOR = 1.2, 5.0, 4.0, 2.5, 1.5
MEDIAN = 180

def nullBlocks(
    ax: Axes,
    blocks: list[dict],
    valueText: Callable[[float], str],
    zero: bool = False,
    headings: bool = True,
    headingWeight: str = "bold"
) -> None:
    """
    blocks: [{"heading": str, "observed": float, "rows": [{"label": str, "values": array, "p": float}]}],
        values already in plotting units. Every block has a heading row, then one row per null
        model; the observed value is shared by the rows of a block.
    Per row: violin of the null values, their 95% interval and median, p at the right.
    Per block: the observed value (red line, valueText(value) above it).
    zero: grey dashed line at 0. headings=False leaves the heading rows empty.
    """
    ticks, labels, position = [], [], 0.0
    for i, block in enumerate(blocks):
        if i:
            ax.axhline(position - 0.675, color="lightgray", linewidth=SEPARATOR, zorder=1)
        if headings:
            ax.annotate(
                block["heading"], (0.015, position), xycoords=("axes fraction", "data"),
                ha="left", va="center", fontsize=TICK_SIZE, color=INK, fontweight=headingWeight
            )
        position += 1
        first = position
        for row in block["rows"]:
            values = np.asarray(row["values"], dtype=float)
            parts = ax.violinplot(
                [values], positions=[position], orientation="horizontal", widths=0.72,
                showextrema=False, showmedians=False
            )
            for body in parts["bodies"]:
                body.set(facecolor=transparent(SLATE, FILL_ALPHA), edgecolor=SLATE, linewidth=EDGE, zorder=2)
            low, high = np.quantile(values, [0.025, 0.975])
            ax.hlines(position, low, high, color=SLATE, linewidth=INTERVAL, zorder=3)
            ax.scatter(np.median(values), position, s=MEDIAN, color="white", edgecolor=SLATE, linewidth=2.5, zorder=4)
            ax.annotate(
                f"p = {row['p']:.3f}", (1.0, position), xycoords=("axes fraction", "data"), xytext=(-8, 0),
                textcoords="offset points", ha="right", va="center", **numberText()
            )
            ticks.append(position)
            labels.append(row["label"])
            position += 1
        top, bottom = first - 0.45, position - 1 + 0.45
        ax.vlines(block["observed"], top, bottom, color=RED, linewidth=OBSERVED, zorder=5)
        ax.annotate(
            valueText(block["observed"]), (block["observed"], top), xytext=(0, 4),
            textcoords="offset points", ha="center", va="bottom", **numberText()
        )
        position += 0.35

    if zero:
        ax.axvline(0, color=REFERENCE, linewidth=ZERO, linestyle="--", zorder=1)
    every = np.concatenate([np.asarray(r["values"], dtype=float) for b in blocks for r in b["rows"]])
    observed = [b["observed"] for b in blocks]
    low = min(every.min(), *observed, *([0] if zero else []))
    high = max(every.max(), *observed, *([0] if zero else []))
    span = high - low
    ax.set_xlim(low - 0.05 * span, high + 0.30 * span)
    ax.set_ylim(position - 0.65, -0.6)  # last row + 0.7
    ax.set_yticks(ticks, labels)
    ax.grid(axis="y", visible=False)

def nullLegend(
    nullLabel: str,
    intervalLabel: str,
    observedLabel: str,
    zeroLabel: str | None = None
) -> tuple[list, list[str]]:
    """Handles and labels for the elements drawn by nullBlocks."""
    handles = [
        Patch(facecolor=transparent(SLATE, FILL_ALPHA), edgecolor=SLATE, linewidth=EDGE),
        Line2D([], [], color=SLATE, linewidth=INTERVAL, marker="o", markersize=12,
               markerfacecolor="white", markeredgecolor=SLATE, markeredgewidth=2.5),
        Line2D([], [], color=RED, linewidth=OBSERVED)
    ]
    labels = [nullLabel, intervalLabel, observedLabel]
    if zeroLabel is not None:
        handles.append(Line2D([], [], color=REFERENCE, linewidth=ZERO, linestyle="--"))
        labels.append(zeroLabel)

    return handles, labels

def legendAbove(ax: Axes, handles: list, labels: list[str], ncol: int = 2) -> None:
    """Legend above the axes, outside the plot (constrained layout keeps room for it)."""
    ax.figure.legend(handles, labels, loc="outside upper center", ncol=ncol, fontsize=NOTE_SIZE, handlelength=2.2)
