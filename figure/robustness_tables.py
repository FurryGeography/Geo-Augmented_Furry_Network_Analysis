import os, json, re
import numpy as np
import pandas as pd

from setting.mytype import PATHS
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from analysis.merge_split import MERGE_SPLIT_RUNS, NULL_RUNS
from .constant import FOLDER, FILES
from .__text import LANGUAGE, text

# Rows of the permutation and merge-split tables: run -> (geographic layer, sample)
TESTS = {
    "bandwidth_250_global": ("Distance, 250 km", "allSample"),
    "bandwidth_250_within_country": ("Distance, 250 km", "allSample"),
    "bandwidth_500_within_country": ("Distance, 500 km", "allSample"),
    "country_global": ("Country only", "allSample"),
    "country_popularity": ("Country only", "allSample"),
    "country_popularity_10": ("Country only", "allSample"),
    "country_global_no_USA": ("Country only", "noUSASample"),
    "country_popularity_no_USA": ("Country only", "noUSASample")
}
# Rows of the seed stability table: network in seed_summary.csv -> label
STABILITY = {
    "following": "following",
    "baseline": "No geography (A0)",
    "distance_250km": "Distance, 250 km",
    "distance_500km": "Distance, 500 km",
    "country": "Country only"
}
STABILITY_RUN = "seed_stability"
SCALE = 1e3  # ΔAMI in units of 10^-3

def robustnessTables(
    dataPath: PATHS,
    language: LANGUAGE = "en",
    tests: dict[str, tuple[str, str]] = TESTS,
    stability: dict[str, str] = STABILITY,
    stabilityRun: str = STABILITY_RUN
) -> dict[str, pd.DataFrame]:
    """
    Tables for robustness and spatial scale (formatted text, ready to paste).

    permutation: ΔAMI, the null mean and 95% interval, z and one-sided p of every permutation test
        (global, popularity-stratified, within-country; all users and US conventions excluded).
    stability: Infomap over 10 seeds (Data/Analysis/seed_stability): communities, AMI with C_F,
        ΔAMI, seeds with ΔAMI > 0, AMI between the seeds' partitions.
    merge: merge-split statistics of every layer and null model (Data/Analysis/merge_split).

    Saved to Data/Figure/<language>: table_permutation_tests.csv, table_seed_stability.csv,
    table_merge_split.csv and tables.md (the three with titles and notes). Returns the tables.
    """
    tables = {
        "permutation": _permutationTable(dataPath, tests, language),
        "stability": _stabilityTable(dataPath, stability, stabilityRun, language),
        "merge": _mergeTable(dataPath, tests, language)
    }
    seeds = pd.read_csv(os.path.join(dataPath, ANALYSIS_FOLDER, stabilityRun, ANALYSIS_FILES.seedResults))["seed"]
    pairs = pd.read_csv(
        os.path.join(dataPath, ANALYSIS_FOLDER, stabilityRun, ANALYSIS_FILES.partitionAgreement)
    )["seed_pairs"].iloc[0]
    notes = {
        "permutation": text("permutationNote", language),
        "stability": text("stabilityNote", language, seeds=f"{seeds.min()}–{seeds.max()}", pairs=int(pairs)),
        "merge": text("mergeTableNote", language)
    }
    titles = {"permutation": "permutationTable", "stability": "stabilityTable", "merge": "mergeTable"}
    names = {"permutation": FILES.permutationTable, "stability": FILES.stabilityTable, "merge": FILES.mergeTable}

    saveDir = os.path.join(dataPath, FOLDER, language)
    os.makedirs(saveDir, exist_ok=True)
    lines = []
    for key, table in tables.items():
        table.to_csv(os.path.join(saveDir, f"{names[key]}.csv"), index=False, encoding="utf-8-sig")
        lines += [f"## {text(titles[key], language)}", "", _markdown(table), "", notes[key], ""]
    with open(os.path.join(saveDir, FILES.tables), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    return tables

# analysis_summary.json of a run
def _summary(
    dataPath: PATHS,
    run: str
) -> dict:
    with open(os.path.join(dataPath, ANALYSIS_FOLDER, run, ANALYSIS_FILES.summary), encoding="utf-8") as f:
        return json.load(f)

def _permutationTable(
    dataPath: PATHS,
    tests: dict[str, tuple[str, str]],
    language: LANGUAGE
) -> pd.DataFrame:
    rows = []
    for run, (layer, sample) in tests.items():
        s = _summary(dataPath, run)
        null = pd.read_csv(
            os.path.join(dataPath, ANALYSIS_FOLDER, run, ANALYSIS_FILES.permutations)
        )["delta_AMI"].to_numpy()
        delta = s["delta_AMI"]
        rows.append({
            text("layer", language): _plain(text(layer, language)),
            text("sample", language): text(sample, language),
            text("nullModel", language): _nullModel(s, language),
            text("usersColumn", language): f"{s['user_nodes']:,}",
            text("conventionsColumn", language): f"{s['convention_nodes']:,}",
            text("deltaColumn", language): _signed(delta * SCALE, 2),
            text("nullMeanColumn", language): _signed(null.mean() * SCALE, 2),
            text("nullIntervalColumn", language): (
                f"[{_signed(np.quantile(null, 0.025) * SCALE, 2)}, {_signed(np.quantile(null, 0.975) * SCALE, 2)}]"
            ),
            "z": f"{(delta - null.mean()) / null.std(ddof=1):.2f}".replace("-", "−"),
            text("pOneSided", language): f"{(1 + int(np.sum(null >= delta))) / (len(null) + 1):.3f}"
        })

    return pd.DataFrame(rows)

def _stabilityTable(
    dataPath: PATHS,
    stability: dict[str, str],
    stabilityRun: str,
    language: LANGUAGE
) -> pd.DataFrame:
    runDir = os.path.join(dataPath, ANALYSIS_FOLDER, stabilityRun)
    summary = pd.read_csv(os.path.join(runDir, ANALYSIS_FILES.seedSummary)).set_index("network")
    agreement = pd.read_csv(os.path.join(runDir, ANALYSIS_FILES.partitionAgreement)).set_index("network")
    rows = []
    for network, label in stability.items():
        s, a = summary.loc[network], agreement.loc[network]
        low, high = int(s["n_user_communities_min"]), int(s["n_user_communities_max"])
        hasAMI, hasDelta = pd.notna(s["AMI_mean"]), pd.notna(s["delta_AMI_mean"])
        rows.append({
            text("networkColumn", language): _plain(text(label, language)),
            text("communitiesColumn", language): f"{low}" if low == high else f"{low}–{high}",
            text("amiSeedColumn", language): f"{s['AMI_mean']:.5f} ({s['AMI_sd']:.5f})" if hasAMI else "—",
            text("deltaSeedColumn", language): (
                f"{_signed(s['delta_AMI_mean'] * SCALE, 2)} "
                f"[{_signed(s['delta_AMI_min'] * SCALE, 2)}, {_signed(s['delta_AMI_max'] * SCALE, 2)}]"
            ) if hasDelta else "—",
            text("positiveColumn", language): (
                f"{round(s['delta_AMI_positive_share'] * s['seeds']):.0f}/{int(s['seeds'])}" if hasDelta else "—"
            ),
            text("agreementColumn", language): (
                f"{a['AMI_between_seeds_mean']:.4f} ({a['AMI_between_seeds_min']:.4f})"
            )
        })

    return pd.DataFrame(rows)

def _mergeTable(
    dataPath: PATHS,
    tests: dict[str, tuple[str, str]],
    language: LANGUAGE
) -> pd.DataFrame:
    mergeDir = os.path.join(dataPath, ANALYSIS_FOLDER, "merge_split")
    observed = pd.read_csv(os.path.join(mergeDir, ANALYSIS_FILES.mergeSplit), encoding="utf-8-sig")
    nulls = pd.read_csv(os.path.join(mergeDir, ANALYSIS_FILES.mergeSplitNull), encoding="utf-8-sig")
    # Run -> the run of its observed networks (one per layer and sample)
    modelOf = {run: model for model, runs in NULL_RUNS.items() for run in runs}

    rows = []
    for run, (layer, sample) in tests.items():
        if run not in modelOf:
            raise ValueError(f"{run} is not in NULL_RUNS (analysis/merge_split.py).")
        obs = observed.set_index("run").loc[MERGE_SPLIT_RUNS[modelOf[run]]]
        null = nulls[nulls["run"] == run].set_index("statistic")
        ratio, same = null.loc["merged_to_split"], null.loc["same_following_merged"]
        rows.append({
            text("layer", language): _plain(text(layer, language)),
            text("sample", language): text(sample, language),
            text("nullModel", language): _nullModel(_summary(dataPath, run), language),
            text("transitionColumn", language): f"{obs['baseline_communities']} → {obs['geographic_communities']}",
            text("retainedColumn", language): f"{obs['retained_share'] * 100:.2f}",
            text("ratioColumn", language): f"{ratio['observed']:.2f}",
            text("ratioNullColumn", language): f"{ratio['null_mean']:.2f}",
            text("pTwoSided", language): f"{ratio['p']:.3f}",
            text("sameColumn", language): f"{same['observed'] * 100:.1f}",
            text("sameNullColumn", language): f"{same['null_mean'] * 100:.1f}",
            text("pOneSided", language): f"{same['p']:.3f}"
        })

    return pd.DataFrame(rows)

def _nullModel(
    summary: dict,
    language: LANGUAGE
) -> str:
    mode = summary["permutation_mode"]
    if mode == "popularity-stratified":
        return text(mode, language, k=int(summary["popularity_strata_count"]))
    return text(mode, language)

# Formula markup ($C_F$, \mathrm{...}) out of a label for a table
def _plain(
    value: str
) -> str:
    return re.sub(r"\\mathrm\{([^}]*)\}", r"\1", value).replace("$", "")

def _signed(
    value: float,
    digits: int
) -> str:
    return f"{value:+.{digits}f}".replace("-", "−")

def _markdown(
    table: pd.DataFrame
) -> str:
    lines = ["| " + " | ".join(table.columns) + " |", "|" + "|".join("---" for _ in table.columns) + "|"]
    lines += ["| " + " | ".join(str(v) for v in row) + " |" for row in table.itertuples(index=False)]
    return "\n".join(lines)
