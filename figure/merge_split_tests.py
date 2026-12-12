import os, json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter, MaxNLocator
from typing import Iterable

from setting.mytype import PATHS
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from .constant import FOLDER, FILES, FORMATS, WIDTH_IN, NOTE_SIZE, INK
from .__style import paperStyle, saveFigure, panelHeading, mathFont
from .__text import LANGUAGE, text
from .__null import nullBlocks, nullLegend

# Rows of the figure: sample -> runs of the country-only layer (one null model each), top to bottom
COUNTRY_RUNS = {
    "allUsers": ("country_global", "country_popularity", "country_popularity_10"),
    "noUSA": ("country_global_no_USA", "country_popularity_no_USA")
}
# Panels: merge-split statistic, axis scale, test direction of its p in merge_split_null.csv
STATISTICS = {
    "merged_to_split": ("ratioTitle", "ratioAxis", 1.0),
    "same_following_merged": ("sameTitle", "sameAxis", 100.0)
}

def mergeSplitFigure(
    dataPath: PATHS,
    language: LANGUAGE = "en",
    runs: dict[str, tuple[str, ...]] = COUNTRY_RUNS,
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 4. Selective community consolidation under real country labels.

    Country-only layer, C_0 (no geography) -> C_g (with country links), user pairs:
    a: merged ÷ split pairs; b: share of the newly merged pairs that are in the same following
    community (C_F). Per null model (row): the null distribution of the 999 permuted networks
    (violin), its 95% interval and median; the observed value (red line, shared by the null models
    of one sample) and p from Data/Analysis/merge_split/merge_split_null.csv (a two-sided,
    b one-sided). Rows grouped by sample: all users, US conventions excluded.

    Reads Data/Analysis/merge_split (summary and null table) and every run's
    merge_split_permutations.csv (replayed nulls) or spatial_permutations.csv.
    Saved to Data/Figure: <language>/fig4_merge_split.<format>, merge_split_tests.csv
    (one row per run and statistic). Returns that table.
    """
    mergeDir = os.path.join(dataPath, ANALYSIS_FOLDER, "merge_split")
    observed = pd.read_csv(os.path.join(mergeDir, ANALYSIS_FILES.mergeSplit), encoding="utf-8-sig")
    tests = pd.read_csv(os.path.join(mergeDir, ANALYSIS_FILES.mergeSplitNull), encoding="utf-8-sig")

    rows, headings = [], {}
    for sample, sampleRuns in runs.items():
        headings[sample] = text(sample, language, n=_summary(dataPath, sampleRuns[0])["user_nodes"])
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

    paperStyle(language)
    weight = "bold" if language == "en" else "normal"
    fig, axes = plt.subplots(1, 2, figsize=(WIDTH_IN, 3.5), sharey=True, gridspec_kw={"wspace": 0.08})
    for letter, ax, (statistic, (title, axis, scale)) in zip("ab", axes, STATISTICS.items()):
        part = table[table["statistic"] == statistic]
        blocks = [{
            "heading": headings[sample],
            "observed": group["observed"].iloc[0] * scale,
            "rows": [
                {"label": _nullLabel(r, language), "values": r.values * scale, "p": r.p}
                for r in group.itertuples()
            ]
        } for sample, group in part.groupby("sample", sort=False)]
        nullBlocks(
            ax, blocks, (lambda v: f"{v:.1f}%") if scale == 100 else (lambda v: f"{v:.2f}"),
            headings=letter == "a", headingWeight=weight
        )
        ax.xaxis.set_major_locator(MaxNLocator(5))
        if scale == 100:
            ax.xaxis.set_major_formatter(PercentFormatter(100, decimals=0))
        ax.set_xlabel(text(axis, language), **mathFont(text(axis, language), language))
        panelHeading(ax, letter, text(title, language), x=0.0, y=1.04)

    handles, labels = nullLegend(
        text("nullDistribution", language, n=int(table["permutations"].iloc[0])),
        text("nullInterval", language), text("observedCountry", language)
    )
    fig.legend(
        handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=3,
        handlelength=1.8, fontsize=NOTE_SIZE, borderpad=0.4
    )
    for i, line in enumerate(text("mergeNote", language).split("\n")):
        fig.text(
            0.5, -0.115 - 0.04 * i, line, ha="center", va="top", fontsize=NOTE_SIZE - 0.5,
            color=INK, **mathFont(line, language)
        )

    saveFigure(fig, dataPath, FILES.mergeSplitTests, formats, language)
    out = table.drop(columns=["values"])
    out.to_csv(os.path.join(dataPath, FOLDER, FILES.mergeSplitSummary), index=False, encoding="utf-8-sig")
    plt.show()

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
    r,
    language: LANGUAGE
) -> str:
    if r.null_model == "popularity-stratified":
        return text(r.null_model, language, k=int(r.strata))
    return text(r.null_model, language)
