import os, json
import numpy as np
import pandas as pd
from tqdm import tqdm
from concurrent.futures import ProcessPoolExecutor, as_completed
from sklearn.metrics import adjusted_rand_score

from setting.mytype import PATHS
from .constant import FOLDER, FILES, PERMUTATION_SEED
from .load_network import loadNetwork
from .__geography import geographyKernel, countryKernel, permutedKernel, popularityStrata
from .__community import pairStatistics
from .bipartite_spatial import _initPermutation, _permutationRecord

# Model -> run in Data/Analysis whose C_0 and C_g are compared. The observed networks of a run do
# not depend on its permutation mode (bandwidth_250_within_country has the same C_g as
# bandwidth_250_global), the nulls do: a null table row for every run in NULL_RUNS.
MERGE_SPLIT_RUNS = {
    "Distance, 250 km": "bandwidth_250_global",
    "Distance, 500 km": "bandwidth_500_within_country",
    "Country only": "country_global",
    "Country only, US conventions excluded": "country_global_no_USA",
    "Distance, 250 km, US conventions excluded": "bandwidth_250_global_no_USA",
    # alpha sensitivity (other weights of the geographic layer, global nulls)
    "Country only, α = 0.10": "country_global_alpha010",
    "Country only, α = 0.50": "country_global_alpha050",
    "Country only, US conventions excluded, α = 0.10": "country_global_no_USA_alpha010",
    "Country only, US conventions excluded, α = 0.50": "country_global_no_USA_alpha050"
}
NULL_RUNS = {
    "Distance, 250 km": ("bandwidth_250_global", "bandwidth_250_within_country"),
    "Distance, 500 km": ("bandwidth_500_within_country",),
    "Country only": ("country_global", "country_popularity", "country_popularity_10"),
    "Country only, US conventions excluded": (
        "country_global_no_USA", "country_popularity_no_USA", "country_popularity_10_no_USA"
    ),
    "Distance, 250 km, US conventions excluded": ("bandwidth_250_global_no_USA",),
    "Country only, α = 0.10": ("country_global_alpha010",),
    "Country only, α = 0.50": ("country_global_alpha050",),
    "Country only, US conventions excluded, α = 0.10": ("country_global_no_USA_alpha010",),
    "Country only, US conventions excluded, α = 0.50": ("country_global_no_USA_alpha050",)
}
# Statistics compared with the null; "greater": one-sided hypothesis, "two-sided": descriptive
NULL_STATISTICS = {
    "same_following_merged": "greater",   # merged pairs share a following community more often
    "same_following_split": "two-sided",
    "merged_to_split": "two-sided",
    "retained_share": "two-sided",
    "merged_share": "two-sided"
}
# Communities listed in the composition of a C_g community
COMPOSITION_TOP = 5

def communityMergeSplit(
    dataPath: PATHS,
    runs: dict[str, str] = MERGE_SPLIT_RUNS,
    nullRuns: dict[str, tuple[str, ...]] = NULL_RUNS,
    runName: str = "merge_split"
) -> pd.DataFrame:
    """
    Community merge-split analysis: how the user communities of the interest network change when
    the links between conventions are added, C_0 (A0) -> C_g (Ag). No new Infomap run: the
    partitions saved by bipartiteSpatialAlignment are compared, so the result does not depend on
    community labels.

    With n_ab the users in C_0 community a and C_g community b, user pairs are
        retained: same a and same b, N_retained = sum_ab C(n_ab, 2)
        split:    same a, different b, N_split = sum_a C(n_a, 2) - N_retained
        merged:   different a, same b, N_merged = sum_b C(n_b, 2) - N_retained
    Merging dominates when N_merged >> N_split while most pairs of C_0 are retained.
    For every kind of pair also the share whose two users are in the same following community
    (C_F): whether the merged pairs are users who follow each other more than random pairs do.

    Null: the same statistics for C_0 -> C_g of every permuted network of a run (mergeSplitNull,
    or spatial_permutations.csv of a run made after the statistics were added). Any links between
    conventions merge communities; the null asks whether the real locations merge users who share
    a following community more often than shuffled locations do (same_following_merged, one-sided;
    the other statistics two-sided, descriptive). Pair statistics weigh large communities most.

    runs: model label -> run in Data/Analysis (user_communities.csv with following_community,
        baseline_interest_community, geographic_interest_community); runs not found are left out.
    nullRuns: model label -> runs whose permutations are the null (one row per run and statistic);
        runs without saved statistics are skipped with a note.

    Saved to Data/Analysis/<runName>:
        merge_split_summary.csv: one row per model
        merge_split_baseline_communities.csv: per model and C_0 community, its users, the C_g
            communities they go to and the share in the largest one
        merge_split_geographic_communities.csv: per model and C_g community, its users, the C_0
            communities they come from and the largest of them
        merge_split_null.csv: per null run and statistic, observed, null mean / sd, z and p
    Returns the summary.
    """
    saveDir = os.path.join(dataPath, FOLDER, runName)
    os.makedirs(saveDir, exist_ok=True)

    summary, baseline, geographic = [], [], []
    for model, run in runs.items():
        if not os.path.exists(os.path.join(dataPath, FOLDER, run, FILES.communities)):
            print(f"{run} not found: {model} left out.")
            continue
        communities = _communities(dataPath, run)
        row, perBaseline, perGeographic = _mergeSplit(
            communities["baseline_interest_community"].to_numpy(),
            communities["geographic_interest_community"].to_numpy(),
            communities["following_community"].to_numpy()
        )
        summary.append({"model": model, "run": run, **row})
        baseline.append(perBaseline.assign(model=model, run=run))
        geographic.append(perGeographic.assign(model=model, run=run))

    summary = pd.DataFrame(summary)
    baseline = pd.concat(baseline, ignore_index=True)
    geographic = pd.concat(geographic, ignore_index=True)
    first = ["model", "run"]
    baseline = baseline[first + [c for c in baseline.columns if c not in first]]
    geographic = geographic[first + [c for c in geographic.columns if c not in first]]

    summary.to_csv(os.path.join(saveDir, FILES.mergeSplit), index=False, encoding="utf-8-sig")
    baseline.to_csv(os.path.join(saveDir, FILES.mergeSplitBaseline), index=False, encoding="utf-8-sig")
    geographic.to_csv(os.path.join(saveDir, FILES.mergeSplitGeographic), index=False, encoding="utf-8-sig")
    print(
        summary[["model", "baseline_communities", "geographic_communities", "retained_share",
                 "merged_share", "merged_to_split", "same_following_merged"]].to_string(index=False)
    )

    # Nulls
    observed = summary.set_index("model")
    tests = []
    for model, nullList in nullRuns.items():
        if model not in observed.index:
            continue
        for run in nullList:
            null, source = _nullStatistics(dataPath, run)
            if null is None:
                print(f"No merge-split null for {run}: run mergeSplitNull(dataPath, '{run}').")
                continue
            with open(os.path.join(dataPath, FOLDER, run, FILES.summary), encoding="utf-8") as f:
                mode = json.load(f)["permutation_mode"]
            for statistic, alternative in NULL_STATISTICS.items():
                tests.append({
                    "model": model, "run": run, "permutation_mode": mode, "null_source": source,
                    **_nullTest(observed.loc[model, statistic], null[statistic].to_numpy(), alternative),
                    "statistic": statistic
                })
    if tests:
        tests = pd.DataFrame(tests)
        tests = tests[["model", "run", "permutation_mode", "statistic"]
                      + [c for c in tests.columns if c not in ("model", "run", "permutation_mode", "statistic")]]
        tests.to_csv(os.path.join(saveDir, FILES.mergeSplitNull), index=False, encoding="utf-8-sig")
        main = tests[tests["statistic"] == "same_following_merged"]
        print(main[["model", "permutation_mode", "observed", "null_mean", "null_sd", "z", "p"]].to_string(index=False))

    return summary

def mergeSplitNull(
    dataPath: PATHS,
    runName: str,
    workers: int = 1,
    maxPermutations: int | None = None,
    showProgress: bool = True
) -> pd.DataFrame:
    """
    Merge-split statistics (C_0 -> permuted C_g) for every permutation of a finished run of
    bipartiteSpatialAlignment, without running it again: its settings are read from
    analysis_summary.json, C_F and C_0 from user_communities.csv, and the shuffled kernels are
    drawn again with the same random generator in the same order, so they are the run's own
    permutations. Infomap runs once per permutation (same trials and seed); the AMI with C_F of
    every permutation is checked against the run's spatial_permutations.csv.

    workers: permutations run in this many processes (as in bipartiteSpatialAlignment).
    maxPermutations: first maxPermutations permutations only, for testing the code; not for results.

    Saved to Data/Analysis/<runName>/merge_split_permutations.csv (after every permutation, so a
    stopped run keeps what is done), with AMI_geographic_formal_run from spatial_permutations.csv.
    Returns that table.
    """
    if workers < 1:
        raise ValueError("workers must be >= 1.")
    runDir = os.path.join(dataPath, FOLDER, runName)
    with open(os.path.join(runDir, FILES.summary), encoding="utf-8") as f:
        settings = json.load(f)
    permutations = int(settings.get("permutations") or 0)
    if not permutations:
        raise ValueError(f"{runName} has no permutations.")
    if settings.get("debug_sample"):
        raise ValueError(f"{runName} is a maxUsers test run.")

    users, conventions, P, _ = loadNetwork(
        dataPath, strict=settings["strict_mentions"],
        excludeCountries=settings.get("excluded_countries") or None
    )
    if P.shape != (settings["user_nodes"], settings["convention_nodes"]):
        raise ValueError(f"The network is not the one of {runName}: {P.shape}.")
    communities = _communities(dataPath, runName)
    if not np.array_equal(communities["uid"].to_numpy(), users["uid"].to_numpy()):
        raise ValueError(f"The users of {runName}/{FILES.communities} are not in network order.")
    cF = communities["following_community"].to_numpy()
    c0 = communities["baseline_interest_community"].to_numpy()

    # The run's shuffles, drawn as in bipartiteSpatialAlignment
    if settings["kernel"] == "distance":
        Kg = geographyKernel(conventions, settings["bandwidth_km"])
    else:
        Kg = countryKernel(conventions)
    strata = None
    if settings["permutation_mode"] == "popularity-stratified":
        strata, _ = popularityStrata(P, int(settings["popularity_strata_count"]))
    rng = np.random.default_rng(settings["seed"] + PERMUTATION_SEED)
    shuffled = [
        permutedKernel(Kg, conventions, rng, settings["permutation_mode"], strata)
        for _ in range(permutations)
    ]
    shuffled = shuffled[:maxPermutations] if maxPermutations else shuffled
    formal = pd.read_csv(os.path.join(runDir, FILES.permutations)).set_index("permutation")["AMI_geographic"]

    records = {}
    def save() -> pd.DataFrame:
        done = pd.DataFrame([records[r] for r in sorted(records)])
        done.insert(2, "AMI_geographic_formal_run", done["permutation"].map(formal).to_numpy())
        done.to_csv(os.path.join(runDir, FILES.mergeSplitPermutations), index=False)
        return done

    initargs = (P, cF, settings["alpha"], int(settings["infomap_trials"]), int(settings["seed"]), c0)
    with tqdm(total=len(shuffled), desc=f"Merge-split null | {runName}", disable=not showProgress) as bar:
        if workers == 1:
            _initPermutation(*initargs)
            for r, Kr in enumerate(shuffled, start=1):
                records[r] = _permutationRecord(r, Kr)
                save()
                bar.update(1)
        else:
            with ProcessPoolExecutor(
                max_workers=workers, initializer=_initPermutation, initargs=initargs
            ) as pool:
                futures = [pool.submit(_permutationRecord, r, Kr) for r, Kr in enumerate(shuffled, start=1)]
                for future in as_completed(futures):
                    record = future.result()
                    records[record["permutation"]] = record
                    save()
                    bar.update(1)

    done = save()
    difference = np.abs(done["AMI_geographic"] - done["AMI_geographic_formal_run"]).max()
    print(
        f"{runName}: {len(done)} permutations; largest AMI difference from the formal run "
        f"{difference:.2e}" + ("" if difference < 1e-12 else "  <- not the same partitions")
    )

    return done

# Saved communities of a run, users in network order
def _communities(
    dataPath: PATHS,
    run: str
) -> pd.DataFrame:
    return pd.read_csv(
        os.path.join(dataPath, FOLDER, run, FILES.communities),
        usecols=["uid", "following_community", "baseline_interest_community", "geographic_interest_community"]
    )

# Per-permutation merge-split statistics of a run: merge_split_permutations.csv, else
# spatial_permutations.csv if it has them
def _nullStatistics(
    dataPath: PATHS,
    run: str
) -> tuple[pd.DataFrame | None, str | None]:
    for name in (FILES.mergeSplitPermutations, FILES.permutations):
        path = os.path.join(dataPath, FOLDER, run, name)
        if os.path.exists(path):
            null = pd.read_csv(path)
            if all(s in null.columns for s in NULL_STATISTICS):
                return null, name
    return None, None

# Observed statistic against its null
def _nullTest(
    observed: float,
    null: np.ndarray,
    alternative: str
) -> dict:
    n = len(null)
    greater = (1 + int(np.sum(null >= observed))) / (n + 1)
    less = (1 + int(np.sum(null <= observed))) / (n + 1)
    sd = float(null.std(ddof=1))
    p = greater if alternative == "greater" else min(1.0, 2 * min(greater, less))

    return {
        "observed": float(observed),
        "null_mean": float(null.mean()),
        "null_sd": sd,
        "null_min": float(null.min()),
        "null_max": float(null.max()),
        "z": (observed - float(null.mean())) / sd if sd > 0 else np.nan,
        "permutations": n,
        "null_at_least_observed": int(np.sum(null >= observed)),
        "p_greater": greater,
        "p_less": less,
        "alternative": alternative,
        "p": p
    }

# Merge-split statistics of two partitions of the same users; C_F for the same-following shares
def _mergeSplit(
    before: np.ndarray,
    after: np.ndarray,
    following: np.ndarray
) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    pairs = pairStatistics(before, after, following)
    users = pd.DataFrame({"a": before, "b": after})
    nA = users.groupby("a").size()
    nB = users.groupby("b").size()
    nAB = users.groupby(["a", "b"]).size()

    # Per C_0 community: where its users go
    perBaseline = pd.DataFrame({
        "baseline_community": nA.index,
        "users": nA.to_numpy(),
        "geographic_communities": nAB.groupby(level="a").size().loc[nA.index].to_numpy(),
        "users_in_main_successor": nAB.groupby(level="a").max().loc[nA.index].to_numpy(),
        "main_successor": nAB.groupby(level="a").idxmax().loc[nA.index].map(lambda ab: ab[1]).to_numpy()
    })
    perBaseline["main_successor_share"] = perBaseline["users_in_main_successor"] / perBaseline["users"]
    perBaseline = perBaseline.sort_values("users", ascending=False, ignore_index=True)

    # Per C_g community: where its users come from
    perGeographic = []
    for b, sources in nAB.groupby(level="b"):
        sources = sources.droplevel("b").sort_values(ascending=False)
        total = int(sources.sum())
        perGeographic.append({
            "geographic_community": b,
            "users": total,
            "baseline_communities": len(sources),
            "largest_source_users": int(sources.iloc[0]),
            "largest_source_share": sources.iloc[0] / total,
            "merged_pairs": total * (total - 1) // 2 - int((sources * (sources - 1) // 2).sum()),
            "sources": "; ".join(f"{a}:{n}" for a, n in sources.head(COMPOSITION_TOP).items())
                       + ("; ..." if len(sources) > COMPOSITION_TOP else "")
        })
    perGeographic = pd.DataFrame(perGeographic).sort_values("users", ascending=False, ignore_index=True)

    unsplit = perBaseline["geographic_communities"] == 1
    multi = perBaseline["users"] >= 2
    row = {
        "users": len(users),
        "baseline_communities": len(nA),
        "geographic_communities": len(nB),
        "baseline_singletons": int((nA == 1).sum()),
        "baseline_unsplit": int(unsplit.sum()),
        "baseline_unsplit_share": float(unsplit.mean()),
        # communities of >= 2 users, which can be split at all
        "baseline_unsplit_multi": int((unsplit & multi).sum()),
        "baseline_unsplit_multi_share": float((unsplit & multi).sum() / multi.sum()),
        "users_in_main_successor": int(perBaseline["users_in_main_successor"].sum()),
        "users_in_main_successor_share": float(perBaseline["users_in_main_successor"].sum() / len(users)),
        "geographic_single_source": int((perGeographic["baseline_communities"] == 1).sum()),
        **pairs,
        "ARI_baseline_geographic": adjusted_rand_score(before, after)
    }

    return row, perBaseline, perGeographic
