import os, json, re
import numpy as np
import pandas as pd

from setting.mytype import PATHS
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from analysis.merge_split import MERGE_SPLIT_RUNS, NULL_RUNS
from .constant import FOLDER, FILES
from .__text import text

# Rows of the permutation and merge-split tables: run -> (geographic layer, sample)
TESTS = {
    "bandwidth_250_global": ("Distance, 250 km", "allSample"),
    "bandwidth_250_within_country": ("Distance, 250 km", "allSample"),
    "bandwidth_500_within_country": ("Distance, 500 km", "allSample"),
    "country_global": ("Country only", "allSample"),
    "country_popularity": ("Country only", "allSample"),
    "country_popularity_10": ("Country only", "allSample"),
    "bandwidth_250_global_no_USA": ("Distance, 250 km", "noUSASample"),
    "country_global_no_USA": ("Country only", "noUSASample"),
    "country_popularity_no_USA": ("Country only", "noUSASample"),
    "country_popularity_10_no_USA": ("Country only", "noUSASample")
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
ALPHA_RUN = "alpha_sensitivity"
# Country-only permutation tests at every alpha: (sample, alpha) -> run
ALPHA_TESTS = {
    ("allSample", 0.10): "country_global_alpha010",
    ("allSample", 0.25): "country_global",
    ("allSample", 0.50): "country_global_alpha050",
    ("noUSASample", 0.10): "country_global_no_USA_alpha010",
    ("noUSASample", 0.25): "country_global_no_USA",
    ("noUSASample", 0.50): "country_global_no_USA_alpha050"
}
SCALE = 1e3  # ΔAMI in units of 10^-3

def robustnessTables(
    dataPath: PATHS,
    tests: dict[str, tuple[str, str]] = TESTS,
    stability: dict[str, str] = STABILITY,
    stabilityRun: str = STABILITY_RUN,
    alphaRun: str = ALPHA_RUN,
    alphaTests: dict[tuple[str, float], str] = ALPHA_TESTS
) -> dict[str, pd.DataFrame]:
    """
    Tables for robustness and spatial scale (formatted text, ready to paste).

    permutation: ΔAMI, the null mean and 95% interval, z and one-sided p of every permutation test
        (global, popularity-stratified, within-country; all users and US conventions excluded).
    stability: Infomap over 10 seeds (Data/Analysis/seed_stability): communities, AMI with C_F,
        ΔAMI, seeds with ΔAMI > 0, AMI between the seeds' partitions.
    merge: merge-split statistics of every layer and null model (Data/Analysis/merge_split).
    alpha: communities, AMI, ΔAMI and merge-split of every layer at every α (Data/Analysis/
        alpha_sensitivity, observed networks); left out if that run is missing.
    alphaTests: Country-only ΔAMI and merge-split permutation tests at every α (global null);
        rows of runs not done yet (or not in merge_split_null.csv) are left out.

    Saved to Data/Figure: table_permutation_tests.csv, table_seed_stability.csv,
    table_merge_split.csv, table_alpha_sensitivity.csv, table_alpha_tests.csv and tables.md (all
    with titles and notes).
    Returns the tables.
    """
    tables = {
        "permutation": _permutationTable(dataPath, tests),
        "stability": _stabilityTable(dataPath, stability, stabilityRun),
        "merge": _mergeTable(dataPath, tests)
    }
    alphaPath = os.path.join(dataPath, ANALYSIS_FOLDER, alphaRun, ANALYSIS_FILES.alphaSensitivity)
    if os.path.exists(alphaPath):
        tables["alpha"] = _alphaTable(alphaPath)
    alphaTestTable = _alphaTestTable(dataPath, alphaTests)
    if len(alphaTestTable):
        tables["alphaTests"] = alphaTestTable
    seeds = pd.read_csv(os.path.join(dataPath, ANALYSIS_FOLDER, stabilityRun, ANALYSIS_FILES.seedResults))["seed"]
    pairs = pd.read_csv(
        os.path.join(dataPath, ANALYSIS_FOLDER, stabilityRun, ANALYSIS_FILES.partitionAgreement)
    )["seed_pairs"].iloc[0]
    notes = {
        "permutation": text("permutationNote"),
        "stability": text("stabilityNote", seeds=f"{seeds.min()}–{seeds.max()}", pairs=int(pairs)),
        "merge": text("mergeTableNote"),
        "alpha": text("alphaNote"),
        "alphaTests": text("alphaTestNote")
    }
    titles = {
        "permutation": "permutationTable", "stability": "stabilityTable", "merge": "mergeTable", "alpha": "alphaTable",
        "alphaTests": "alphaTestTable"
    }
    names = {
        "permutation": FILES.permutationTable, "stability": FILES.stabilityTable, "merge": FILES.mergeTable,
        "alpha": FILES.alphaTable, "alphaTests": FILES.alphaTestTable
    }

    saveDir = os.path.join(dataPath, FOLDER)
    os.makedirs(saveDir, exist_ok=True)
    lines = []
    for key, table in tables.items():
        table.to_csv(os.path.join(saveDir, f"{names[key]}.csv"), index=False, encoding="utf-8-sig")
        lines += [f"## {text(titles[key])}", "", _markdown(table), "", notes[key], ""]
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
    tests: dict[str, tuple[str, str]]
) -> pd.DataFrame:
    rows = []
    for run, (layer, sample) in tests.items():
        s = _summary(dataPath, run)
        null = pd.read_csv(
            os.path.join(dataPath, ANALYSIS_FOLDER, run, ANALYSIS_FILES.permutations)
        )["delta_AMI"].to_numpy()
        delta = s["delta_AMI"]
        rows.append({
            text("layer"): _plain(text(layer)),
            text("sample"): text(sample),
            text("nullModel"): _nullModel(s),
            text("usersColumn"): f"{s['user_nodes']:,}",
            text("conventionsColumn"): f"{s['convention_nodes']:,}",
            text("deltaColumn"): _signed(delta * SCALE, 2),
            text("nullMeanColumn"): _signed(null.mean() * SCALE, 2),
            text("nullIntervalColumn"): (
                f"[{_signed(np.quantile(null, 0.025) * SCALE, 2)}, {_signed(np.quantile(null, 0.975) * SCALE, 2)}]"
            ),
            "z": f"{(delta - null.mean()) / null.std(ddof=1):.2f}".replace("-", "−"),
            text("pOneSided"): f"{(1 + int(np.sum(null >= delta))) / (len(null) + 1):.3f}"
        })

    return pd.DataFrame(rows)

def _stabilityTable(
    dataPath: PATHS,
    stability: dict[str, str],
    stabilityRun: str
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
            text("networkColumn"): _plain(text(label)),
            text("communitiesColumn"): f"{low}" if low == high else f"{low}–{high}",
            text("amiSeedColumn"): f"{s['AMI_mean']:.5f} ({s['AMI_sd']:.5f})" if hasAMI else "—",
            text("deltaSeedColumn"): (
                f"{_signed(s['delta_AMI_mean'] * SCALE, 2)} "
                f"[{_signed(s['delta_AMI_min'] * SCALE, 2)}, {_signed(s['delta_AMI_max'] * SCALE, 2)}]"
            ) if hasDelta else "—",
            text("positiveColumn"): (
                f"{round(s['delta_AMI_positive_share'] * s['seeds']):.0f}/{int(s['seeds'])}" if hasDelta else "—"
            ),
            text("agreementColumn"): (
                f"{a['AMI_between_seeds_mean']:.4f} ({a['AMI_between_seeds_min']:.4f})"
            )
        })

    return pd.DataFrame(rows)

def _mergeTable(
    dataPath: PATHS,
    tests: dict[str, tuple[str, str]]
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
            text("layer"): _plain(text(layer)),
            text("sample"): text(sample),
            text("nullModel"): _nullModel(_summary(dataPath, run)),
            text("transitionColumn"): f"{obs['baseline_communities']} → {obs['geographic_communities']}",
            text("retainedColumn"): f"{obs['retained_share'] * 100:.2f}",
            text("ratioColumn"): f"{ratio['observed']:.2f}",
            text("ratioNullColumn"): f"{ratio['null_mean']:.2f}",
            text("pTwoSided"): f"{ratio['p']:.3f}",
            text("sameColumn"): f"{same['observed'] * 100:.1f}",
            text("sameNullColumn"): f"{same['null_mean'] * 100:.1f}",
            text("pOneSided"): f"{same['p']:.3f}"
        })

    return pd.DataFrame(rows)

def _alphaTable(
    path: str
) -> pd.DataFrame:
    alpha = pd.read_csv(path)
    rows = []
    for r in alpha.itertuples():
        rows.append({
            text("layer"): _plain(text(r.model)),
            "α": f"{r.alpha:.2f}",
            text("transitionColumn"): f"{r.baseline_communities} → {r.geographic_communities}",
            text("amiGeoColumn"): f"{r.AMI_geographic:.4f}",
            text("deltaColumn"): _signed(r.delta_AMI * SCALE, 2),
            text("retainedColumn"): f"{r.retained_share * 100:.2f}",
            text("ratioColumn"): f"{r.merged_to_split:.2f}",
            text("sameColumn"): f"{r.same_following_merged * 100:.1f}"
        })

    return pd.DataFrame(rows)

def _alphaTestTable(
    dataPath: PATHS,
    alphaTests: dict[tuple[str, float], str]
) -> pd.DataFrame:
    nullPath = os.path.join(dataPath, ANALYSIS_FOLDER, "merge_split", ANALYSIS_FILES.mergeSplitNull)
    nulls = pd.read_csv(nullPath, encoding="utf-8-sig") if os.path.exists(nullPath) else None
    rows = []
    for (sample, alpha), run in alphaTests.items():
        runDir = os.path.join(dataPath, ANALYSIS_FOLDER, run)
        if nulls is None or not os.path.exists(os.path.join(runDir, ANALYSIS_FILES.summary)):
            continue
        merge = nulls[nulls["run"] == run].set_index("statistic")
        s = _summary(dataPath, run)
        if len(merge) == 0 or s.get("permutations") != 999 or not np.isclose(s["alpha"], alpha):
            continue  # not finished, or not this alpha
        null = pd.read_csv(os.path.join(runDir, ANALYSIS_FILES.permutations))["delta_AMI"].to_numpy()
        delta = s["delta_AMI"]
        ratio, same = merge.loc["merged_to_split"], merge.loc["same_following_merged"]
        rows.append({
            text("sample"): text(sample),
            "α": f"{alpha:.2f}",
            text("deltaColumn"): _signed(delta * SCALE, 2),
            text("nullMeanColumn"): _signed(null.mean() * SCALE, 2),
            "z": f"{(delta - null.mean()) / null.std(ddof=1):.2f}".replace("-", "−"),
            text("deltaP"): f"{(1 + int(np.sum(null >= delta))) / (len(null) + 1):.3f}",
            text("ratioColumn"): f"{ratio['observed']:.2f}",
            text("ratioNullColumn"): f"{ratio['null_mean']:.2f}",
            text("ratioP"): f"{ratio['p']:.3f}",
            text("sameColumn"): f"{same['observed'] * 100:.1f}",
            text("sameNullColumn"): f"{same['null_mean'] * 100:.1f}",
            text("sameP"): f"{same['p']:.3f}"
        })

    return pd.DataFrame(rows)

def _nullModel(
    summary: dict
) -> str:
    mode = summary["permutation_mode"]
    if mode == "popularity-stratified":
        return text(mode, k=int(summary["popularity_strata_count"]))
    return text(mode)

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
