"""
Permutation nulls drawn as rows (Figures 3b and 4): one row per null model, rows in blocks, panels
side by side lined up row by row, labels inside the plot.
"""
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
# Rows labelled inside the plot (nullLayout): heading line -> first label line, label line ->
# its violin, violin -> next label line, extra space between blocks; violin height (y units)
HEADING_STEP, LABEL_STEP, ROW_STEP, BLOCK_GAP, VIOLIN = 0.9, 0.75, 0.95, 0.4, 0.7
# Text boxes over lines and grid
LABEL_BOX = dict(boxstyle="round,pad=0.1", facecolor="white", edgecolor="none", alpha=0.9)

def nullLayout(*panels: list[dict]) -> dict:
    """
    Rows labelled inside the plot, for panels that line up row by row: the y of every block
    heading and of every row's violin, top to bottom. Per block a heading line, then per row a
    label line with the violin under it. panels: the blocks of each panel,
        [{"heading": str, "observed": float, "rows": [{"label": str, "values": array, "p": float}]}],
        values in plotting units, the observed value shared by the rows of a block (headings and
        row labels are used here); the layout holds every heading and row of any panel, in order of
        first appearance.
    Returns {"headings": {heading: y}, "rows": {(heading, label): y}, "separators": [y],
    "ylim": (bottom, top)} (y axis inverted).
    """
    structure = {}
    for blocks in panels:
        for block in blocks:
            labels = structure.setdefault(block["heading"], [])
            labels += [row["label"] for row in block["rows"] if row["label"] not in labels]
    layout = {"headings": {}, "rows": {}, "separators": []}
    y = 0.0
    for i, (heading, labels) in enumerate(structure.items()):
        if i:
            y += BLOCK_GAP
            layout["separators"].append(y - (ROW_STEP + BLOCK_GAP - VIOLIN / 2) / 2)
        layout["headings"][heading] = y
        y += HEADING_STEP
        for label in labels:
            layout["rows"][(heading, label)] = y + LABEL_STEP
            y += LABEL_STEP + ROW_STEP
    layout["ylim"] = (y - ROW_STEP + VIOLIN / 2 + 0.3, -0.6)

    return layout

def nullPanel(
    ax: Axes,
    blocks: list[dict],
    layout: dict,
    valueText: Callable[[float], str],
    zero: bool = False,
    labels: bool = True,
    missing: str | None = None
) -> None:
    """
    One panel's blocks (as in nullLayout) drawn at the rows of a nullLayout, labels inside the
    plot: block headings (bold) and row labels above the violins, at the left. labels=False draws
    the rows only (a panel sharing the rows of a labelled one); missing: text written in the
    blocks and rows of the layout this panel does not have (with the row label). Per row the
    violin of the null values, their 95% interval and median, p at the right (note size); per
    block the observed value (red line through its rows, valueText(value) on its heading line).
    zero: grey dashed line at 0. No y ticks.
    """
    for y in layout["separators"]:
        ax.axhline(y, color="lightgray", linewidth=SEPARATOR, zorder=1)
    if labels:
        for heading, y in layout["headings"].items():
            ax.annotate(
                heading, (0.015, y), xycoords=("axes fraction", "data"), ha="left", va="center",
                fontsize=TICK_SIZE, fontweight="bold", color=INK, bbox=LABEL_BOX, zorder=6
            )
    drawn = {}
    for block in blocks:
        heading = block["heading"]
        drawn[heading] = {row["label"] for row in block["rows"]}
        ys = []
        for row in block["rows"]:
            y = layout["rows"][(heading, row["label"])]
            _nullRow(ax, row, y, VIOLIN)
            if labels:
                ax.annotate(
                    row["label"], (0.035, y - LABEL_STEP), xycoords=("axes fraction", "data"),
                    ha="left", va="center", fontsize=TICK_SIZE, color=INK, bbox=LABEL_BOX, zorder=6
                )
            ys.append(y)
        top = layout["headings"][heading]
        ax.vlines(block["observed"], top + 0.35, max(ys) + VIOLIN / 2, color=RED, linewidth=OBSERVED, zorder=5)
        ax.annotate(
            valueText(block["observed"]), (block["observed"], top), ha="center", va="center",
            bbox=LABEL_BOX, zorder=6, **numberText()
        )
    if missing is not None:
        note = dict(xycoords=("axes fraction", "data"), ha="center", va="center", fontsize=NOTE_SIZE, color="gray")
        for heading, top in layout["headings"].items():
            rows = {label: y for (h, label), y in layout["rows"].items() if h == heading}
            if heading not in drawn:
                ax.annotate(missing, (0.5, (top + max(rows.values())) / 2), **note)
                continue
            # Rows of a tested block that this panel has not: label and note on the row
            for label, y in rows.items():
                if label in drawn[heading]:
                    continue
                if labels:
                    ax.annotate(
                        label, (0.035, y - LABEL_STEP), xycoords=("axes fraction", "data"),
                        ha="left", va="center", fontsize=TICK_SIZE, color=INK, bbox=LABEL_BOX, zorder=6
                    )
                ax.annotate(missing, (0.5, y), **note)

    if zero:
        ax.axvline(0, color=REFERENCE, linewidth=ZERO, linestyle="--", zorder=1)
    every = np.concatenate([np.asarray(r["values"], dtype=float) for b in blocks for r in b["rows"]])
    observed = [b["observed"] for b in blocks]
    low = min(every.min(), *observed, *([0] if zero else []))
    high = max(every.max(), *observed, *([0] if zero else []))
    span = high - low
    ax.set_xlim(low - 0.05 * span, high + 0.30 * span)
    ax.set_ylim(*layout["ylim"])
    ax.set_yticks([])
    ax.grid(axis="y", visible=False)

# One null row at y: violin of the values, 95% interval and median, p at the right of the axes
def _nullRow(
    ax: Axes,
    row: dict,
    y: float,
    width: float
) -> None:
    values = np.asarray(row["values"], dtype=float)
    parts = ax.violinplot(
        [values], positions=[y], orientation="horizontal", widths=width,
        showextrema=False, showmedians=False
    )
    for body in parts["bodies"]:
        body.set(facecolor=transparent(SLATE, FILL_ALPHA), edgecolor=SLATE, linewidth=EDGE, zorder=2)
    low, high = np.quantile(values, [0.025, 0.975])
    ax.hlines(y, low, high, color=SLATE, linewidth=INTERVAL, zorder=3)
    ax.scatter(np.median(values), y, s=MEDIAN, color="white", edgecolor=SLATE, linewidth=2.5, zorder=4)
    ax.annotate(
        f"p = {row['p']:.3f}", (1.0, y), xycoords=("axes fraction", "data"), xytext=(-8, 0),
        textcoords="offset points", ha="right", va="center", **numberText()
    )

def nullLegend(
    nullLabel: str,
    intervalLabel: str,
    observedLabel: str,
    zeroLabel: str | None = None
) -> tuple[list, list[str]]:
    """Handles and labels for the elements drawn by nullPanel."""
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
