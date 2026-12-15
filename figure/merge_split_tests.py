import os, json
import numpy as np
import pandas as pd
from matplotlib.ticker import PercentFormatter, MaxNLocator
from typing import Iterable

from __plot import plt
from setting.mytype import PATHS
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from .constant import FOLDER, FILES, FORMATS
from .__style import paperStyle, saveFigure, saveCaptions
from .__text import text
from .__null import nullLayout, nullPanel, nullLegend

# Rows of the figure: sample -> runs of the country-only layer (one null model each), top to bottom
COUNTRY_RUNS = {
    "allUsers": ("country_global", "country_popularity", "country_popularity_10"),
    "noUSA": ("country_global_no_USA", "country_popularity_no_USA", "country_popularity_10_no_USA")
}
# Panels, left to right: merge-split statistic -> axis label, axis scale, format of the observed value
STATISTICS = {
    "merged_to_split": ("ratioAxis", 1.0, "{:.2f}"),
    "same_following_merged": ("sameAxis", 100.0, "{:.1f}%")
}

def mergeSplitFigure(
    dataPath: PATHS,
    runs: dict[str, tuple[str, ...]] = COUNTRY_RUNS,
    figsize: str = "W",
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 4 (fig4_merge_split). Selective community consolidation under real country labels: both
    statistics in one figure, side by side, rows shared (labels inside the left panel), one legend
    below.

    Country-only layer, C_0 (no geography) -> C_g (with country links), user pairs:
    4a (left): user pairs merged per pair split; 4b (right): share of the newly merged pairs that
    are in the same following community (C_F). Per null model (row): the null distribution of the
    999 permuted networks (violin), its 95% interval and median; the observed value (red line,
    shared by the null models of one sample, value on the sample's heading line) and p from
    Data/Analysis/merge_split/merge_split_null.csv (4a two-sided, 4b one-sided). Rows grouped by
    sample: all users, US conventions excluded.

    figsize: name of a FIG_SIZE of __plot ("W" 26 x 12 in by default).

    Reads Data/Analysis/merge_split (summary and null table) and every run's
    merge_split_permutations.csv (replayed nulls) or spatial_permutations.csv.
    Saved to Data/Figure: fig4_merge_split.<format>, title and notes in figures.md;
    merge_split_tests.csv (one row per run and statistic). Returns that table.
    """
    mergeDir = os.path.join(dataPath, ANALYSIS_FOLDER, "merge_split")
    observed = pd.read_csv(os.path.join(mergeDir, ANALYSIS_FILES.mergeSplit), encoding="utf-8-sig")
    tests = pd.read_csv(os.path.join(mergeDir, ANALYSIS_FILES.mergeSplitNull), encoding="utf-8-sig")

    rows, headings = [], {}
    for sample, sampleRuns in runs.items():
        headings[sample] = text(sample, n=_summary(dataPath, sampleRuns[0])["user_nodes"])
        for run in sampleRuns:
            s = _summary(dataPath, run)
            null = _null(dataPath, run)
            obs = observed.loc[observed["run"] == _observedRun(run, observed), :]
            if len(obs) != 1:
                raise ValueError(f"No observed merge-split statistics for {run}.")
            for statistic in STATISTICS:
                test = tests[(tests["run"] == run) & (tests["statistic"] == statistic)]
                if len(test) != 1:
                    raise ValueError(f"{run} / {statistic} is not in {ANALYSIS_FILES.mergeSplitNull}.")
                values = null[statistic].to_numpy()
                rows.append({
                    "sample": sample, "run": run, "statistic": statistic,
                    "null_model": s["permutation_mode"], "strata": s.get("popularity_strata_count"),
                    "users": s["user_nodes"], "permutations": len(values),
                    "observed": float(obs[statistic].iloc[0]),
                    "null_median": float(np.median(values)),
                    "null_low": float(np.quantile(values, 0.025)),
                    "null_high": float(np.quantile(values, 0.975)),
                    "null_min": float(values.min()), "null_max": float(values.max()),
                    "alternative": test["alternative"].iloc[0], "p": float(test["p"].iloc[0]),
                    "values": values
                })
    table = pd.DataFrame(rows)

    paperStyle()
    handles, labels = nullLegend(
        text("nullDistribution", n=int(table["permutations"].iloc[0])),
        text("nullInterval"), text("observedCountry")
    )
    panels = []
    for statistic, (_, scale, _) in STATISTICS.items():
        part = table[table["statistic"] == statistic]
        panels.append([{
            "heading": headings[sample],
            "observed": group["observed"].iloc[0] * scale,
            "rows": [
                {"label": _nullLabel(r), "values": r.values * scale, "p": r.p}
                for r in group.itertuples()
            ]
        } for sample, group in part.groupby("sample", sort=False)])
    layout = nullLayout(*panels)
    figure = plt.subplot(figsize, 1, 2)
    figure.axs[0].get_subplotspec().get_gridspec().set_height_ratios([14, 1])  # legend row: its legend
    for i, (ax, blocks, (axis, scale, valueFormat)) in enumerate(zip(figure.axs, panels, STATISTICS.values())):
        nullPanel(ax, blocks, layout, valueFormat.format, labels=i == 0)
        ax.xaxis.set_major_locator(MaxNLocator(5))
        if scale == 100:
            ax.xaxis.set_major_formatter(PercentFormatter(100, decimals=0))
        ax.set_xlabel(text(axis))
    figure.legend(handles, labels, ncol=3, handlelength=2.2)
    saveFigure(figure.fig, dataPath, FILES.merge, formats)

    saveCaptions(dataPath, {FILES.merge: (text("mergeTitle"), f"{text('mergeNote')} {text('mergePNote')}")})
    out = table.drop(columns=["values"])
    out.to_csv(os.path.join(dataPath, FOLDER, FILES.mergeSplitSummary), index=False, encoding="utf-8-sig")

    return out

# analysis_summary.json of a run
def _summary(
    dataPath: PATHS,
    run: str
) -> dict:
    with open(os.path.join(dataPath, ANALYSIS_FOLDER, run, ANALYSIS_FILES.summary), encoding="utf-8") as f:
        return json.load(f)

# Merge-split statistics of a run's permuted networks: the replayed nulls if there, else the run's own
def _null(
    dataPath: PATHS,
    run: str
) -> pd.DataFrame:
    runDir = os.path.join(dataPath, ANALYSIS_FOLDER, run)
    for name in (ANALYSIS_FILES.mergeSplitPermutations, ANALYSIS_FILES.permutations):
        path = os.path.join(runDir, name)
        if os.path.exists(path):
            null = pd.read_csv(path)
            if set(STATISTICS) <= set(null.columns):
                return null
    raise ValueError(f"{run} has no merge-split statistics of its permutations.")

# Run whose observed networks a test uses (the summary has one row per layer and sample)
def _observedRun(
    run: str,
    observed: pd.DataFrame
) -> str:
    if run in set(observed["run"]):
        return run
    return "country_global_no_USA" if run.endswith("no_USA") else "country_global"

# Row label: the null model
def _nullLabel(
    r
) -> str:
    if r.null_model == "popularity-stratified":
        return text(r.null_model, k=int(r.strata))
    return text(r.null_model)
