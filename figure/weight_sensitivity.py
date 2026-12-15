import os, json
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import PercentFormatter, MaxNLocator
from typing import Iterable

from __plot import plt, TICK_SIZE
from setting.mytype import PATHS
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from .constant import FOLDER, FILES, FORMATS, INK, RED, BLUE, ORANGE, SLATE, REFERENCE
from .__style import paperStyle, saveFigure, saveCaptions
from .__text import text
from .__null import INTERVAL, MEDIAN, ZERO, LABEL_BOX
from .merge_split_tests import _null as _permutedMergeSplit

ALPHAS = (0.10, 0.25, 0.50)
# (a) Alignment: sample (column, left to right) -> geographic layer -> source of its ΔAMI:
# ("model", model of alpha_sensitivity.csv, every α) or ("run", a run in Data/Analysis, its α only)
ALIGNMENT = {
    "allUsers": {
        "Country only": ("model", "Country only"),
        "Distance, 250 km": ("model", "Distance, 250 km"),
        "Distance, 500 km": ("model", "Distance, 500 km")
    },
    "noUSA": {
        "Country only": ("model", "Country only, US conventions excluded"),
        "Distance, 250 km": ("run", "bandwidth_250_global_no_USA")
    }
}
# (b) Merging, (c) Selectivity: sample -> α -> country-only run with the global null
COUNTRY_TESTS = {
    "allUsers": {0.10: "country_global_alpha010", 0.25: "country_global", 0.50: "country_global_alpha050"},
    "noUSA": {0.10: "country_global_no_USA_alpha010", 0.25: "country_global_no_USA", 0.50: "country_global_no_USA_alpha050"}
}
# Panels (b), (c): merge-split statistic -> axis label, axis scale
STATISTICS = {
    "merged_to_split": ("mergeRateAxis", 1.0),
    "same_following_merged": ("sameShareAxis", 100.0)
}
# Colour and marker of each layer; country only is red in every panel (the observed value)
LAYER_STYLE = {
    "Country only": (RED, "o"),
    "Distance, 250 km": (BLUE, "s"),
    "Distance, 500 km": (ORANGE, "^")
}
LINE, MARKER = 3.0, 15      # observed lines (pt) and markers (pt) for size "SINGLE"
SCALE = 1e3                 # ΔAMI in units of 10^-3

def weightSensitivityFigure(
    dataPath: PATHS,
    alignment: dict[str, dict[str, tuple[str, str]]] = ALIGNMENT,
    countryTests: dict[str, dict[float, str]] = COUNTRY_TESTS,
    figsize: str = "SINGLE",
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 5 (fig5_weight_sensitivity). Sensitivity to the weight of the geographic layer, α =
    0.10, 0.25, 0.50 (0.25 in the main analysis). Columns: all users (left), US conventions
    excluded (right), the sample named inside its top panel; rows top to bottom, y shared along a row:
    (a) Alignment: ΔAMI of every geographic layer at the α it was run at (observed networks;
        without US conventions the 250 km layer only at α = 0.25); ΔAMI = 0 grey dashed.
    (b) Merging: user pairs merged per pair split, C_0 -> C_g, country-only layer.
    (c) Selectivity: share of the merged pairs in the same following community (C_F), country only.
    In (b) and (c) per α the global null of its 999 permuted networks (country labels shuffled
    among all conventions; mean and 95% interval) and the observed value (red, drawn on top), both
    at the α tick, as the points of (a).
    One legend below; x shared (α as categories); a blank band above every row for its letter.

    alignment: sample -> layer -> ("model", model of Data/Analysis/alpha_sensitivity/
        alpha_sensitivity.csv) or ("run", run in Data/Analysis); countryTests: sample -> α -> run.
    figsize: name of a FIG_SIZE of __plot ("SINGLE" 17 x 17 in by default: three rows need more
        than 12 in at these text sizes).

    Reads alpha_sensitivity.csv, the runs' analysis_summary.json and their merge-split
    permutations, Data/Analysis/merge_split (observed values and p).
    Saved to Data/Figure: fig5_weight_sensitivity.<format>, title and notes in figures.md;
    weight_sensitivity.csv (one row per sample, panel, layer and α). Returns that table.
    """
    alphaTable = pd.read_csv(
        os.path.join(dataPath, ANALYSIS_FOLDER, "alpha_sensitivity", "alpha_sensitivity.csv"), encoding="utf-8-sig"
    )
    mergeDir = os.path.join(dataPath, ANALYSIS_FOLDER, "merge_split")
    observed = pd.read_csv(os.path.join(mergeDir, ANALYSIS_FILES.mergeSplit), encoding="utf-8-sig").set_index("run")
    tests = pd.read_csv(os.path.join(mergeDir, ANALYSIS_FILES.mergeSplitNull), encoding="utf-8-sig")

    rows, users = [], {}
    for sample, layers in alignment.items():
        users[sample] = _summary(dataPath, next(iter(countryTests[sample].values())))["user_nodes"]
        for layer, (source, name) in layers.items():
            if source == "model":
                part = alphaTable[alphaTable["model"] == name]
                points = list(zip(part["alpha"], part["delta_AMI"]))
            else:
                s = _summary(dataPath, name)
                points = [(s["alpha"], s["delta_AMI"])]
            for alpha, delta in points:
                rows.append({"sample": sample, "panel": "alignment", "layer": layer, "alpha": round(float(alpha), 2),
                             "observed": delta * SCALE})
    for sample, runs in countryTests.items():
        for alpha, run in runs.items():
            null = _permutedMergeSplit(dataPath, run)
            for statistic, (_, scale) in STATISTICS.items():
                values = null[statistic].to_numpy() * scale
                test = tests[(tests["run"] == run) & (tests["statistic"] == statistic)]
                rows.append({
                    "sample": sample, "panel": statistic, "layer": "Country only", "alpha": alpha, "run": run,
                    "observed": float(observed.loc[run, statistic]) * scale,
                    "null_mean": float(values.mean()),
                    "null_low": float(np.quantile(values, 0.025)),
                    "null_high": float(np.quantile(values, 0.975)),
                    "permutations": len(values),
                    "p": float(test["p"].iloc[0]) if len(test) == 1 else np.nan,
                    "alternative": test["alternative"].iloc[0] if len(test) == 1 else ""
                })
    table = pd.DataFrame(rows)

    paperStyle()
    x = {alpha: i for i, alpha in enumerate(ALPHAS)}
    samples = list(alignment)
    # Panels stacked (rows a, b, c), one column per sample. No legend row: it would make every gap
    # between the rows as tall as the one above the legend
    figure = plt.subplot(figsize, 1 + len(STATISTICS), len(samples), legend=False, sharex=True)
    grid = np.array(figure.axs).reshape(1 + len(STATISTICS), len(samples))
    for row in grid:  # y shared along a row, tick labels in the left column only
        for ax in row[1:]:
            ax.sharey(row[0])
            ax.tick_params(axis="y", labelleft=False)
    for j, sample in enumerate(samples):
        part = table[table["sample"] == sample]

        # (a) Alignment
        ax = grid[0, j]
        ax.axhline(0, color=REFERENCE, linewidth=ZERO, linestyle="--", zorder=1)
        for layer, (color, marker) in LAYER_STYLE.items():
            points = part[(part["panel"] == "alignment") & (part["layer"] == layer)].sort_values("alpha")
            if len(points):
                ax.plot(
                    [x[a] for a in points["alpha"]], points["observed"], color=color, marker=marker,
                    linewidth=LINE, markersize=MARKER, markeredgecolor="white", markeredgewidth=1.5, zorder=3
                )

        # (b) Merging, (c) Selectivity: global null and observed (on top) at every α
        for ax, statistic in zip(grid[1:, j], STATISTICS):
            points = part[part["panel"] == statistic].sort_values("alpha")
            positions = np.array([x[a] for a in points["alpha"]])
            ax.vlines(positions, points["null_low"], points["null_high"], color=SLATE, linewidth=INTERVAL, zorder=2)
            ax.scatter(positions, points["null_mean"], s=MEDIAN, color="white", edgecolor=SLATE, linewidth=2.5, zorder=3)
            ax.plot(
                positions, points["observed"], color=RED, marker="o", linewidth=LINE, markersize=MARKER,
                markeredgecolor="white", markeredgewidth=1.5, zorder=4
            )
    grid[0, 0].set_ylabel(text("deltaAxis"))
    for ax, (axis, scale) in zip(grid[1:, 0], STATISTICS.values()):
        ax.yaxis.set_major_locator(MaxNLocator(5))
        if scale == 100:
            ax.yaxis.set_major_formatter(PercentFormatter(100, decimals=0))
        ax.set_ylabel(text(axis))
    # The sample, inside the top panel of its column (two lines)
    low, high = grid[0, 0].get_ylim()
    grid[0, 0].set_ylim(low, high + 0.3 * (high - low))
    for ax, sample in zip(grid[0], samples):
        ax.annotate(
            text(sample, n=int(users[sample])).replace(" (", "\n(", 1), (0.03, 0.95), xycoords="axes fraction",
            ha="left", va="top", fontsize=TICK_SIZE, fontweight="bold", color=INK, bbox=LABEL_BOX, zorder=6
        )
    for ax in figure.axs:
        ax.set_xticks(range(len(ALPHAS)), [f"{a:.2f}" for a in ALPHAS])
        ax.set_xlim(-0.5, len(ALPHAS) - 0.5)
        ax.grid(axis="x", visible=False)
    for ax in grid[-1]:
        ax.set_xlabel(text("alphaAxis"))

    handles = [
        Line2D([], [], color=color, marker=marker, linewidth=LINE, markersize=MARKER,
               markeredgecolor="white", markeredgewidth=1.5)
        for color, marker in LAYER_STYLE.values()
    ] + [
        Line2D([], [], color=SLATE, linewidth=INTERVAL, marker="o", markersize=12,
               markerfacecolor="white", markeredgecolor=SLATE, markeredgewidth=2.5),
        Line2D([], [], color=REFERENCE, linewidth=ZERO, linestyle="--")
    ]
    labels = [text("countryObserved")] + [text(layer) for layer in list(LAYER_STYLE)[1:]] + [
        text("globalNull"), text("zero")
    ]
    figure.legend(handles, labels, ncol=2, handlelength=2.6)  # column 1 the layers, column 2 null and zero
    saveFigure(figure.fig, dataPath, FILES.weightSensitivity, formats, fitLegend=True, letterRows=True)

    saveCaptions(dataPath, {FILES.weightSensitivity: (
        text("weightTitle"), text("weightNote", allUsers=int(users["allUsers"]), noUSA=int(users["noUSA"]))
    )})
    table.to_csv(os.path.join(dataPath, FOLDER, FILES.weightSensitivitySummary), index=False, encoding="utf-8-sig")

    return table

# analysis_summary.json of a run
def _summary(
    dataPath: PATHS,
    run: str
) -> dict:
    with open(os.path.join(dataPath, ANALYSIS_FOLDER, run, ANALYSIS_FILES.summary), encoding="utf-8") as f:
        return json.load(f)
