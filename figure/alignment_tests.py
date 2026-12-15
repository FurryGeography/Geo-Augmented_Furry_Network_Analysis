import os, json
import numpy as np
import pandas as pd
from typing import Iterable

from setting.mytype import PATHS
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from .constant import FOLDER, FILES, FORMATS, FIG_SIZE, BLUE, REFERENCE
from .__style import paperStyle, newFigure, saveFigure, saveCaptions, numberText, signed
from .__text import text
from .__null import nullBlocks, nullLegend, legendAbove

# Figure 3a: AMI(C_F, C) of every representation, (run, summary key)
OBSERVED = {
    "No geography (A0)": ("country_global", "AMI_baseline"),
    "Distance, 250 km": ("bandwidth_250_global", "AMI_geographic"),
    "Distance, 500 km": ("bandwidth_500_within_country", "AMI_geographic"),
    "Country only": ("country_global", "AMI_geographic")
}
# Figures 3b, 3c: sample (title key) -> geographic layer -> its tests (one null model each), top
# to bottom. Tests of one layer and sample share the observed networks (same ΔAMI).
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
# File of each sample's figure
TEST_FILES = {"testsAllTitle": FILES.testsAll, "testsNoUSATitle": FILES.testsNoUSA}
SCALE = 1e3  # ΔAMI printed in units of 10^-3

def alignmentTestFigure(
    dataPath: PATHS,
    observed: dict[str, tuple[str, str]] = OBSERVED,
    tests: dict[str, dict[str, tuple[str, ...]]] = TESTS,
    figsize: str | tuple[float, float] = FIG_SIZE,
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 3. National organisation against global, popularity-stratified and within-country nulls;
    one figure per panel.

    3a (fig3a_observed_ami): observed AMI(C_F, C) of the user-convention network without geography
       and with each geographic layer (all users; seed and trials as in the runs).
    3b (fig3b_tests_all_users), 3c (fig3c_tests_no_usa, US conventions excluded): one row per
       permutation test, grouped by geographic layer. Per row the null ΔAMI of the 999 permuted
       networks (violin, 95% interval, median) and the one-sided p; per layer the observed ΔAMI
       (red), shared by its tests; ΔAMI = 0 grey dashed. The null models test different things
       (global: any locations; popularity-stratified: locations of conventions of similar
       popularity; within-country: locations inside each country); a significant test next to a
       non-significant one is not itself a significant difference between them.

    Keys of observed and the layers of tests are labels in figure/__text.py; the keys of tests
        are those of TEST_FILES.
    figsize: __plot figure size ("D" 13 x 12 in by default).

    Reads Data/Analysis/<run>/analysis_summary.json and spatial_permutations.csv.
    Saved to Data/Figure: fig3a_observed_ami.<format>, fig3b_tests_all_users.<format>,
    fig3c_tests_no_usa.<format>, titles and notes in figures.md; alignment_tests.csv
    (one row per test). Returns that table.
    """
    rows, panels = [], {}
    for title, layers in tests.items():
        blocks = []
        for layer, runs in layers.items():
            block = {"heading": text(layer), "rows": []}
            for run in runs:
                row = _testRow(dataPath, run, layer)
                rows.append(row)
                if "observed" in block and abs(block["observed"] - row["delta_AMI"] * SCALE) > 1e-9:
                    raise ValueError(f"{run}: ΔAMI differs from the other tests of {layer}.")
                block["observed"] = row["delta_AMI"] * SCALE
                block["rows"].append({
                    "label": _nullLabel(row), "values": _null(dataPath, run) * SCALE,
                    "p": row["p_one_sided"]
                })
            blocks.append(block)
        panels[title] = (blocks, rows[-1]["users"])
    table = pd.DataFrame(rows)
    paperStyle()

    # 3a: observed AMI
    fig, ax = newFigure(figsize)
    names = list(observed)
    ami = np.array([_summary(dataPath, run)[key] for run, key in observed.values()])
    y = np.arange(len(names))[::-1]
    ax.axvline(ami[0], color=REFERENCE, linewidth=2.5, linestyle="--", zorder=1)
    ax.scatter(ami, y, s=400, color=BLUE, edgecolor="white", linewidth=1.5, zorder=3)
    for yi, value in zip(y, ami):
        label = f"{value:.4f}" if value == ami[0] else f"{value:.4f} ({signed(value - ami[0], 4)})"
        left = value < ami[0]
        ax.annotate(
            label, (value, yi), xytext=(-16 if left else 16, 0), textcoords="offset points",
            va="center", ha="right" if left else "left", **numberText()
        )
    ax.set_yticks(y, [text(name) for name in names])
    span = ami.max() - ami.min()
    ax.set_xlim(ami.min() - 0.75 * span, ami.max() + 0.75 * span)
    ax.set_ylim(-0.6, len(names) - 0.4)
    ax.set_xlabel(text("amiAxis"))
    ax.set_ylabel(text("network"))
    saveFigure(fig, dataPath, FILES.observedAMI, formats)
    captions = {FILES.observedAMI: (text("alignmentTitle"), text("alignmentNote"))}

    # 3b, 3c: tests of one sample each
    handles, labels = nullLegend(
        text("nullDistribution", n=int(table["permutations"].iloc[0])),
        text("nullInterval"), text("observedDelta"), text("zero")
    )
    for title, (blocks, users) in panels.items():
        fig, ax = newFigure(figsize)
        nullBlocks(ax, blocks, lambda v: signed(v, 2), zero=True)
        ax.set_xlabel(text("deltaAxis"))
        legendAbove(ax, handles, labels)
        saveFigure(fig, dataPath, TEST_FILES[title], formats)
        captions[TEST_FILES[title]] = (
            text(title, n=int(users)),
            f"{text('nullModelsNote')} {text('testNote')}"
        )

    saveCaptions(dataPath, captions)
    table.to_csv(os.path.join(dataPath, FOLDER, FILES.alignmentSummary), index=False, encoding="utf-8-sig")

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
    row: dict
) -> str:
    if row["permutation_mode"] == "popularity-stratified":
        return text("popularity-stratified", k=int(row["popularity_strata"]))
    return text(row["permutation_mode"])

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
