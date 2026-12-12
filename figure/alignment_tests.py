import os, json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from typing import Iterable

from setting.mytype import PATHS
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from .constant import FOLDER, FILES, FORMATS, WIDTH_IN, NOTE_SIZE, INK, BLUE, REFERENCE
from .__style import paperStyle, saveFigure, panelHeading, numberText, mathFont, signed
from .__text import LANGUAGE, text
from .__null import nullBlocks, nullLegend

# Panel a: AMI(C_F, C) of every representation, (run, summary key)
OBSERVED = {
    "No geography (A0)": ("country_global", "AMI_baseline"),
    "Distance, 250 km": ("bandwidth_250_global", "AMI_geographic"),
    "Distance, 500 km": ("bandwidth_500_within_country", "AMI_geographic"),
    "Country only": ("country_global", "AMI_geographic")
}
# Panels b, c: sample -> geographic layer -> its tests (one null model each), top to bottom.
# Tests of one layer and sample share the observed networks (same ΔAMI).
TESTS = {
    "testsAllTitle": {
        "Distance, 250 km": ("bandwidth_250_global", "bandwidth_250_within_country"),
        "Distance, 500 km": ("bandwidth_500_within_country",),
        "Country only": ("country_global", "country_popularity", "country_popularity_10")
    },
    "testsNoUSATitle": {
        "Country only": ("country_global_no_USA", "country_popularity_no_USA")
    }
}
SCALE = 1e3  # ΔAMI printed in units of 10^-3

def alignmentTestFigure(
    dataPath: PATHS,
    language: LANGUAGE = "en",
    observed: dict[str, tuple[str, str]] = OBSERVED,
    tests: dict[str, dict[str, tuple[str, ...]]] = TESTS,
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 3. National organisation against global, popularity-stratified and within-country nulls.

    a: observed AMI(C_F, C) of the user-convention network without geography and with each
       geographic layer (all users; seed and trials as in the runs).
    b (all users), c (US conventions excluded): one row per permutation test, grouped by
       geographic layer. Per row the null ΔAMI of the 999 permuted networks (violin, 95% interval,
       median) and the one-sided p; per layer the observed ΔAMI (red), shared by its tests;
       ΔAMI = 0 grey dashed. The null models test different things (global: any locations;
       popularity-stratified: locations of conventions of similar popularity; within-country:
       locations inside each country); a significant test next to a non-significant one is not
       itself a significant difference between them.

    language: "en" or "zh". Keys of observed and the layers of tests are the English labels in
        figure/__text.py.

    Reads Data/Analysis/<run>/analysis_summary.json and spatial_permutations.csv.
    Saved to Data/Figure: <language>/fig3_alignment_tests.<format>, alignment_tests.csv
    (one row per test). Returns that table.
    """
    rows, panels = [], {}
    for title, layers in tests.items():
        blocks = []
        for layer, runs in layers.items():
            block = {"heading": text(layer, language), "rows": []}
            for run in runs:
                row = _testRow(dataPath, run, layer)
                rows.append(row)
                if "observed" in block and abs(block["observed"] - row["delta_AMI"] * SCALE) > 1e-9:
                    raise ValueError(f"{run}: ΔAMI differs from the other tests of {layer}.")
                block["observed"] = row["delta_AMI"] * SCALE
                block["rows"].append({
                    "label": _nullLabel(row, language), "values": _null(dataPath, run) * SCALE,
                    "p": row["p_one_sided"]
                })
            blocks.append(block)
        panels[title] = (blocks, rows[-1]["users"])
    table = pd.DataFrame(rows)

    paperStyle(language)
    units = [len(layers) + sum(len(r) for r in layers.values()) for layers in tests.values()]
    fig = plt.figure(figsize=(WIDTH_IN, 2.3 + 0.27 * sum(units)))
    outer = fig.add_gridspec(
        1 + len(tests), 3, height_ratios=[5.5] + units, hspace=0.62, wspace=0.3
    )
    weight = "bold" if language == "en" else "normal"

    # a: observed AMI
    ax = fig.add_subplot(outer[0, :2])
    names = list(observed)
    ami = np.array([_summary(dataPath, run)[key] for run, key in observed.values()])
    y = np.arange(len(names))[::-1]
    ax.axvline(ami[0], color=REFERENCE, linewidth=1.2, linestyle="--", zorder=1)
    ax.scatter(ami, y, s=36, color=BLUE, edgecolor="white", linewidth=0.6, zorder=3)
    for yi, value in zip(y, ami):
        label = f"{value:.4f}" if value == ami[0] else f"{value:.4f} ({signed(value - ami[0], 4, language)})"
        left = value < ami[0]
        ax.annotate(
            label, (value, yi), xytext=(-7 if left else 7, 0), textcoords="offset points",
            va="center", ha="right" if left else "left", **numberText(fontsize=NOTE_SIZE + 0.5)
        )
    ax.set_yticks(y, [text(name, language) for name in names])
    for label in ax.get_yticklabels():
        label.set(**mathFont(label.get_text(), language))
    span = ami.max() - ami.min()
    ax.set_xlim(ami.min() - 0.75 * span, ami.max() + 0.75 * span)
    ax.set_ylim(-0.6, len(names) - 0.4)
    ax.set_xlabel(text("amiAxis", language), **mathFont(text("amiAxis", language), language))
    ax.set_ylabel(text("network", language))
    panelHeading(ax, "a", text("alignmentTitle", language), x=0.0, y=1.07)

    # Free cell: legend and the null models
    key = fig.add_subplot(outer[0, 2])
    key.set_axis_off()
    handles, labels = nullLegend(
        text("nullDistribution", language, n=int(table["permutations"].iloc[0])),
        text("nullInterval", language), text("observedDelta", language), text("zero", language)
    )
    key.legend(
        handles, labels, loc="upper left", bbox_to_anchor=(-0.02, 1.08), handlelength=1.8,
        fontsize=NOTE_SIZE, borderpad=0.5, labelspacing=0.45
    )
    for i, line in enumerate(text("nullDefinitions", language).split("\n")):
        key.text(
            0.0, 0.36 - 0.1 * i, line, transform=key.transAxes, fontsize=NOTE_SIZE, color=INK,
            va="top", ha="left", fontweight=weight if i == 0 else "normal"
        )

    # b, c: tests
    for row, (letter, (title, (blocks, users))) in enumerate(zip("bc", panels.items()), start=1):
        axis = fig.add_subplot(outer[row, :])
        nullBlocks(axis, blocks, lambda v: signed(v, 2, language), zero=True, headingWeight=weight)
        axis.set_xlabel(text("deltaAxis", language))
        panelHeading(axis, letter, text(title, language, n=int(users)), x=0.0, y=1.0 + 0.32 / units[row - 1])

    # Note below
    for i, line in enumerate(text("testNote", language).split("\n")):
        fig.text(
            0.5, 0.03 - 0.02 * i, line, ha="center", va="top", fontsize=NOTE_SIZE - 0.5,
            color=INK, **mathFont(line, language)
        )

    saveFigure(fig, dataPath, FILES.alignmentTests, formats, language)
    table.to_csv(os.path.join(dataPath, FOLDER, FILES.alignmentSummary), index=False, encoding="utf-8-sig")
    plt.show()

    return table

# analysis_summary.json of a run
def _summary(
    dataPath: PATHS,
    run: str
) -> dict:
    with open(os.path.join(dataPath, ANALYSIS_FOLDER, run, ANALYSIS_FILES.summary), encoding="utf-8") as f:
        return json.load(f)

# Null ΔAMI of a run's permutations
def _null(
    dataPath: PATHS,
    run: str
) -> np.ndarray:
    return pd.read_csv(
        os.path.join(dataPath, ANALYSIS_FOLDER, run, ANALYSIS_FILES.permutations)
    )["delta_AMI"].to_numpy()

# Row label of a test: its null model
def _nullLabel(
    row: dict,
    language: LANGUAGE
) -> str:
    if row["permutation_mode"] == "popularity-stratified":
        return text("popularity-stratified", language, k=int(row["popularity_strata"]))
    return text(row["permutation_mode"], language)

# One test: observed and null summary
def _testRow(
    dataPath: PATHS,
    run: str,
    layer: str
) -> dict:
    s = _summary(dataPath, run)
    null = _null(dataPath, run)
    delta = s["delta_AMI"]
    sd = float(null.std(ddof=1))

    return {
        "run": run,
        "sample": "US conventions excluded" if s.get("excluded_countries") else "All users",
        "model": layer,
        "permutation_mode": s["permutation_mode"],
        "popularity_strata": s.get("popularity_strata_count"),
        "excluded_countries": ", ".join(s.get("excluded_countries") or []),
        "users": s["user_nodes"],
        "conventions": s["convention_nodes"],
        "infomap_trials": s["infomap_trials"],
        "permutations": len(null),
        "AMI_baseline": s["AMI_baseline"],
        "AMI_geographic": s["AMI_geographic"],
        "delta_AMI": delta,
        "null_mean": float(null.mean()),
        "null_sd": sd,
        "null_low": float(np.quantile(null, 0.025)),
        "null_high": float(np.quantile(null, 0.975)),
        "z": (delta - float(null.mean())) / sd,
        "null_at_least_observed": int(np.sum(null >= delta)),
        "p_one_sided": (1 + int(np.sum(null >= delta))) / (len(null) + 1)
    }
