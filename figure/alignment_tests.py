import os, json
import numpy as np
import pandas as pd
from matplotlib.ticker import MaxNLocator
from typing import Iterable

from __plot import plt, TICK_SIZE
from setting.mytype import PATHS
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from .constant import FOLDER, FILES, FORMATS, BLUE, INK, REFERENCE
from .__style import paperStyle, saveFigure, saveCaptions, numberText, signed
from .__text import text
from .__null import nullLayout, nullPanel, nullLegend, LABEL_BOX

# Figure 3a: AMI(C_F, C) of every representation, (run, summary key)
OBSERVED = {
    "No geography (A0)": ("country_global", "AMI_baseline"),
    "Distance, 250 km": ("bandwidth_250_global", "AMI_geographic"),
    "Distance, 500 km": ("bandwidth_500_within_country", "AMI_geographic"),
    "Country only": ("country_global", "AMI_geographic")
}
# Figure 3b: sample (its name in the caption, panels left to right) -> geographic layer -> its tests
# (one null model each), top to bottom. Tests of one layer and sample share the observed networks (same ΔAMI).
TESTS = {
    "allUsers": {
        "Distance, 250 km": ("bandwidth_250_global", "bandwidth_250_within_country"),
        "Distance, 500 km": ("bandwidth_500_within_country",),
        "Country only": ("country_global", "country_popularity", "country_popularity_10")
    },
    "noUSA": {
        "Distance, 250 km": ("bandwidth_250_global_no_USA",),
        "Country only": ("country_global_no_USA", "country_popularity_no_USA", "country_popularity_10_no_USA")
    }
}
SCALE = 1e3  # ΔAMI printed in units of 10^-3

def alignmentTestFigure(
    dataPath: PATHS,
    observed: dict[str, tuple[str, str]] = OBSERVED,
    tests: dict[str, dict[str, tuple[str, ...]]] = TESTS,
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 3. National organisation against global, popularity-stratified and within-country nulls.
    Row labels are written inside the plots (no y axis labels). 3a "D_1_4" (6.5 x 12 in) and 3b
    "D_3_4" (19.5 x 12 in) side by side are "W".

    3a (fig3a_observed_ami): observed AMI(C_F, C) of the user-convention network without geography
       and with each geographic layer (all users; seed and trials as in the runs); network name
       above its point, value and difference from no geography below it.
    3b (fig3b_permutation_tests): all users (left) and US conventions excluded (right), rows lined
       up, one legend below; no panel titles (samples and users in the caption). One row per permutation test, grouped by geographic layer (heading,
       then the null model above its row). Per row the null ΔAMI of the 999 permuted networks
       (violin, 95% interval, median) and the one-sided p; per layer the observed ΔAMI (red, value
       on the heading line), shared by its tests; ΔAMI = 0 grey dashed. Layers not tested in a
       sample: "Not tested". The null models test different things (global: any locations;
       popularity-stratified: locations of conventions of similar popularity; within-country:
       locations inside each country); a significant test next to a non-significant one is not
       itself a significant difference between them.

    Keys of observed and the layers of tests are labels in figure/__text.py; the keys of tests
        (allUsers, noUSA) name the samples in the caption of 3b.

    Reads Data/Analysis/<run>/analysis_summary.json and spatial_permutations.csv.
    Saved to Data/Figure: fig3a_observed_ami.<format>, fig3b_permutation_tests.<format>, titles
    and notes in figures.md; alignment_tests.csv (one row per test). Returns that table.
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

    # 3a: observed AMI, one row per network (top to bottom), name above its point
    fig, ax = plt.figure("D_1_4")
    names = list(observed)
    ami = np.array([_summary(dataPath, run)[key] for run, key in observed.values()])
    ax.axvline(ami[0], color=REFERENCE, linewidth=2.5, linestyle="--", zorder=1)
    ax.scatter(ami, range(len(names)), s=400, color=BLUE, edgecolor="white", linewidth=1.5, zorder=3)
    for y, (name, value) in enumerate(zip(names, ami)):
        ax.annotate(
            text(name), (0.04, y - 0.3), xycoords=("axes fraction", "data"), ha="left", va="center",
            fontsize=TICK_SIZE, color=INK, bbox=LABEL_BOX
        )
        label = f"{value:.4f}" if y == 0 else f"{value:.4f}\n{signed(value - ami[0], 4)}"
        ax.annotate(
            label, (value, y), xytext=(0, -22), textcoords="offset points", ha="center", va="top",
            bbox=LABEL_BOX, **numberText()
        )
    span = ami.max() - ami.min()
    ax.set_xlim(ami.min() - 0.5 * span, ami.max() + 0.5 * span)
    ax.xaxis.set_major_locator(MaxNLocator(4))
    ax.set_ylim(len(names) - 0.45, -0.6)
    ax.set_yticks([])
    ax.set_xlabel(text("amiAxis"))
    saveFigure(fig, dataPath, FILES.observedAMI, formats)
    captions = {FILES.observedAMI: (text("alignmentTitle"), text("alignmentNote"))}

    # 3b: tests of both samples side by side, rows lined up, one legend below
    handles, labels = nullLegend(
        text("nullDistribution", n=int(table["permutations"].iloc[0])),
        text("nullInterval"), text("observedDelta"), text("zero")
    )
    layout = nullLayout(*(blocks for blocks, _ in panels.values()))
    figure = plt.subplot("D_3_4", 1, 2)
    figure.axs[0].get_subplotspec().get_gridspec().set_height_ratios([10, 1])  # legend row: its legend
    for ax, (title, (blocks, users)) in zip(figure.axs, panels.items()):
        nullPanel(ax, blocks, layout, lambda v: signed(v, 2), zero=True, missing=text("notTested"))
        ax.set_xlabel(text("deltaAxis"))
    figure.legend(handles, labels, ncol=2, handlelength=2.2)
    saveFigure(figure.fig, dataPath, FILES.tests, formats)
    captions[FILES.tests] = (
        text("testsTitle", **{title: int(users) for title, (_, users) in panels.items()}),
        f"{text('nullModelsNote')} {text('testNote')} {text('notTestedNote')}"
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
