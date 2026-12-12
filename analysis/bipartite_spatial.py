import os, json
import numpy as np
import pandas as pd
from tqdm import tqdm
from typing import Literal
from concurrent.futures import ProcessPoolExecutor, as_completed
from scipy import sparse
from sklearn.metrics import adjusted_mutual_info_score

from setting.mytype import PATHS
from .constant import FOLDER, FILES, BANDWIDTH_KM, ALPHA, TRIALS, SEED, PERMUTATION_SEED, POPULARITY_STRATA
from .load_network import loadNetwork
from .__geography import geographyKernel, countryKernel, permutedKernel, alternativeKernel, popularityStrata as strataOf
from .__interest_graph import interestGraph
from .__community import infomapCommunities, pairStatistics

def bipartiteSpatialAlignment(
    dataPath: PATHS,
    runName: str = "main",
    strict: bool = False,
    excludeCountries: list[str] | None = None,

    # Geographic layer
    kernel: Literal["distance", "country"] = "distance",
    bandwidthKm: float = BANDWIDTH_KM,
    alpha: float = ALPHA,
    alternativeLocations: PATHS | None = None,

    # Infomap and permutation test
    trials: int = TRIALS,
    permutations: int = 0,
    permutationMode: Literal["global", "within-country", "popularity-stratified"] = "global",
    popularityStrata: int = POPULARITY_STRATA,
    seed: int = SEED,
    workers: int = 1,

    saveKernel: bool = False,
    maxUsers: int | None = None,
    showProgress: bool = True
) -> dict:
    """
    Do communities of convention interest match following communities better once
    conventions near each other are linked? (method B: geographically augmented
    user-convention network, no user-user projection, no top-k, no edge cut)

    C_F: Infomap communities of the following network F (directed).
    C_0: user communities of A0 = [[0, P], [P.T, 0]], users and the conventions they mention.
    C_g: user communities of Ag = [[0, P], [P.T, alpha * K~]], K = exp(-distance / bandwidthKm)
         between different conventions, rescaled so its total weight is alpha x the total
         mention weight.
    Only user nodes are compared: ΔAMI = AMI(C_F, C_g) - AMI(C_F, C_0).

    kernel "country": K = 1 between different conventions of the same country, else 0
        (bandwidthKm not used). Control model: same mention network and same alpha, but
        only country membership instead of distance. Needs permutationMode "global"
        (shuffling within countries leaves this kernel unchanged).
    alpha and bandwidthKm are modelling choices: fix them before looking at AMI and report
        a few other values as sensitivity, not the one with the largest ΔAMI.
    strict: use B_strict (bare abbreviations such as MFF left out).
    excludeCountries: leave out the conventions of these countries (e.g. ["USA"]) and the users
        who mention no other convention; C_F is then found on the follows between the users left.
        A sensitivity check: AMI is not comparable with a run on all users, ΔAMI and p are.
    alternativeLocations: csv (convention_id, latitude, longitude) moving some conventions,
        for checking how much ΔAMI depends on their locations.
    permutations: number of shuffles of convention locations; 0 for a first run.
        permutationMode "global": any convention can take any location;
        "within-country": only among conventions of the same country;
        "popularity-stratified": only among conventions of similar popularity. Conventions are
        ranked by distinct mentioning users and cut into popularityStrata equal-size groups;
        locations (and so countries) are shuffled within each group. The mention network and the
        number of conventions per country stay the same, and so does the set of countries of
        every popularity group: a check that the result is not only the countries of a few much
        mentioned conventions. Works with both kernels.
        One-sided p = (1 + #(null ΔAMI >= ΔAMI)) / (permutations + 1).
        Every permutation also records the merge-split pair statistics of C_0 -> permuted C_g
        (see communityMergeSplit).
    trials, seed: used for every Infomap run, C_F, A0, Ag and every permuted network alike.
    workers: permutations run in this many processes; the results do not depend on it
        (the shuffles are drawn in order first, every network uses the same seed).
    maxUsers: first maxUsers users only, for testing the code; not for results.

    Saved to Data/Analysis/<runName>: user_communities.csv, convention_communities.csv,
    analysis_summary.json, spatial_permutations.csv (permutations > 0),
    geographic_kernel.csv (saveKernel). Returns the summary.
    """
    if kernel not in ("distance", "country"):
        raise ValueError("kernel must be 'distance' or 'country'.")
    if permutationMode not in ("global", "within-country", "popularity-stratified"):
        raise ValueError("permutationMode must be 'global', 'within-country' or 'popularity-stratified'.")
    if trials < 1 or workers < 1 or permutations < 0:
        raise ValueError("trials and workers must be >= 1, permutations must be >= 0.")
    if kernel == "country":
        if permutations and permutationMode == "within-country":
            raise ValueError(
                "Shuffling within countries leaves the country kernel unchanged; "
                "use permutationMode='global'."
            )
        if alternativeLocations is not None:
            raise ValueError("alternativeLocations moves coordinates, which the country kernel does not use.")

    saveDir = os.path.join(dataPath, FOLDER, runName)
    os.makedirs(saveDir, exist_ok=True)

    users, conventions, P, F = loadNetwork(
        dataPath, strict=strict, excludeCountries=excludeCountries, maxUsers=maxUsers
    )
    n, m = P.shape
    strata = mentionUsers = None
    if permutationMode == "popularity-stratified":
        strata, mentionUsers = strataOf(P, popularityStrata)

    if kernel == "distance":
        Kg = geographyKernel(conventions, bandwidthKm)
    else:
        Kg = countryKernel(conventions)
    if saveKernel:
        pd.DataFrame(
            Kg,
            index=conventions["convention_id"],
            columns=conventions["convention_id"]
        ).to_csv(os.path.join(saveDir, FILES.kernel), encoding="utf-8-sig")

    # Communities of every node (users first, then conventions) of the interest network for K
    def interestCommunities(K: np.ndarray | None, a: float) -> tuple[np.ndarray, float, dict]:
        A, stats = interestGraph(P, K, a)
        labels, codelength = infomapCommunities(A, directed=False, trials=trials, seed=seed)
        return labels, codelength, stats

    # Only user nodes are compared with C_F
    def ami(labels: np.ndarray) -> float:
        return float(adjusted_mutual_info_score(cF, labels[:n]))

    total = 3 + (alternativeLocations is not None) + permutations
    with tqdm(total=total, desc="Alignment | F communities", disable=not showProgress) as bar:
        # C_F
        cF, codeF = infomapCommunities(F, directed=True, trials=trials, seed=seed)
        bar.update(1)

        # C_0
        bar.set_description("Alignment | A0 communities")
        c0, code0, stats0 = interestCommunities(None, 0.0)
        bar.update(1)

        # C_g
        bar.set_description("Alignment | Ag communities")
        cg, codeG, statsG = interestCommunities(Kg, alpha)
        bar.update(1)

        ami0, amiG = ami(c0), ami(cg)
        delta = amiG - ami0

        userCommunities = pd.DataFrame({
            "uid": users["uid"].to_numpy(),
            "did": users["did"].to_numpy(),
            "following_community": cF,
            "baseline_interest_community": c0[:n],
            "geographic_interest_community": cg[:n]
        })
        conventionCommunities = pd.DataFrame({
            "conv_idx": conventions["conv_idx"].to_numpy(),
            "convention_id": conventions["convention_id"].to_numpy(),
            "name": conventions["name"].to_numpy(),
            "baseline_interest_community": c0[n:],
            "geographic_interest_community": cg[n:]
        })
        if strata is not None:
            conventionCommunities["mention_users"] = mentionUsers
            conventionCommunities["popularity_stratum"] = strata
        summary = {
            "method": "unprojected_weighted_heterogeneous_network",
            "user_nodes": int(n),
            "convention_nodes": int(m),
            "following_directed_edges": int(F.nnz),
            "kernel": kernel,
            "bandwidth_km": float(bandwidthKm) if kernel == "distance" else None,
            "alpha": float(alpha),
            "strict_mentions": bool(strict),
            "excluded_countries": sorted(excludeCountries) if excludeCountries else [],
            "countries": int(conventions["country"].nunique()),
            "baseline": stats0,
            "geographic": statsG,
            "n_follow_user_communities": int(np.unique(cF).size),
            "n_baseline_user_communities": int(np.unique(c0[:n]).size),
            "n_geographic_user_communities": int(np.unique(cg[:n]).size),
            "codelength_follow": codeF,
            "codelength_baseline_heterogeneous": code0,
            "codelength_geographic_heterogeneous": codeG,
            "AMI_baseline": ami0,
            "AMI_geographic": amiG,
            "delta_AMI": delta,
            "permutations": int(permutations),
            "permutation_mode": permutationMode,
            "popularity_strata_count": int(popularityStrata) if strata is not None else None,
            "popularity_strata": _strataSummary(strata, mentionUsers, conventions) if strata is not None else None,
            "seed": seed,
            "infomap_trials": int(trials),
            "debug_sample": maxUsers is not None
        }

        # Other convention locations
        if alternativeLocations is not None:
            bar.set_description("Alignment | alternative locations")
            Ka, nMoved = alternativeKernel(conventions, alternativeLocations, bandwidthKm)
            ca, _, _ = interestCommunities(Ka, alpha)
            amiA = ami(ca)
            userCommunities["alternative_geo_community"] = ca[:n]
            conventionCommunities["alternative_geo_community"] = ca[n:]
            summary.update({
                "alternative_locations": str(alternativeLocations),
                "alternative_conventions_moved": int(nMoved),
                "AMI_alternative_locations": amiA,
                "delta_AMI_alternative_locations": amiA - ami0,
                "change_in_delta_AMI": amiA - amiG
            })
            bar.update(1)

        userCommunities.to_csv(os.path.join(saveDir, FILES.communities), index=False)
        conventionCommunities.to_csv(
            os.path.join(saveDir, FILES.conventionCommunities), index=False, encoding="utf-8-sig"
        )

        # Permutation test: C_g again with shuffled convention locations (same trials and seed)
        if permutations:
            rng = np.random.default_rng(seed + PERMUTATION_SEED)
            shuffled = [
                permutedKernel(Kg, conventions, rng, permutationMode, strata) for _ in range(permutations)
            ]
            records = {}

            # Saved after every permutation, so a stopped run keeps what is done
            def save() -> pd.DataFrame:
                done = pd.DataFrame([records[r] for r in sorted(records)])
                done.insert(2, "delta_AMI", done["AMI_geographic"] - ami0)
                done.to_csv(os.path.join(saveDir, FILES.permutations), index=False)
                return done

            bar.set_description(f"Alignment | {permutations} permutations")
            if workers == 1:
                _initPermutation(P, cF, alpha, trials, seed, c0[:n])
                for r, Kr in enumerate(shuffled, start=1):
                    records[r] = _permutationRecord(r, Kr)
                    save()
                    bar.update(1)
            else:
                with ProcessPoolExecutor(
                    max_workers=workers,
                    initializer=_initPermutation,
                    initargs=(P, cF, alpha, trials, seed, c0[:n])
                ) as pool:
                    futures = [
                        pool.submit(_permutationRecord, r, Kr)
                        for r, Kr in enumerate(shuffled, start=1)
                    ]
                    for future in as_completed(futures):
                        record = future.result()
                        records[record["permutation"]] = record
                        save()
                        bar.update(1)

            null = save()["delta_AMI"].to_numpy()
            summary.update({
                "permutation_null_mean": float(null.mean()),
                "permutation_null_sd": float(null.std(ddof=1)) if len(null) > 1 else None,
                "permutation_p_one_sided": float((1 + int(np.sum(null >= delta))) / (len(null) + 1))
            })
        bar.set_description("Alignment")

    with open(os.path.join(saveDir, FILES.summary), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(
        f"Users: {n:,}; conventions: {m}; mentions: {P.nnz:,}; F edges: {F.nnz:,}"
        + (f"; excluded: {', '.join(sorted(excludeCountries))}" if excludeCountries else "")
    )
    print(
        f"Ag: {statsG['geographic_convention_edges']:,} convention-convention edges, "
        f"alpha = {alpha}, "
        + (f"bandwidth = {bandwidthKm} km" if kernel == "distance" else "same country only")
    )
    print(
        f"User communities: F {summary['n_follow_user_communities']:,}, "
        f"A0 {summary['n_baseline_user_communities']:,}, Ag {summary['n_geographic_user_communities']:,}"
    )
    print(f"AMI(C_F, C_0) = {ami0:.6f}; AMI(C_F, C_g) = {amiG:.6f}; ΔAMI = {delta:+.6f}")
    if alternativeLocations is not None:
        print(f"Alternative locations: ΔAMI = {summary['delta_AMI_alternative_locations']:+.6f}")
    if permutations:
        print(
            f"Permutation test ({permutationMode}, {permutations}): "
            f"p = {summary['permutation_p_one_sided']:.4f}, "
            f"null ΔAMI mean = {summary['permutation_null_mean']:+.6f}"
        )

    return summary

# Size and countries of every popularity stratum (saved in the summary)
def _strataSummary(
    strata: np.ndarray,
    mentionUsers: np.ndarray,
    conventions: pd.DataFrame
) -> list[dict]:
    country = conventions["country"].to_numpy(dtype=object)
    out = []
    for k in np.unique(strata):
        mask = strata == k
        counts = pd.Series(country[mask]).value_counts()
        out.append({
            "stratum": int(k),
            "conventions": int(mask.sum()),
            "mention_users_min": int(mentionUsers[mask].min()),
            "mention_users_max": int(mentionUsers[mask].max()),
            "countries": int(counts.size),
            "largest_country": str(counts.index[0]),
            "largest_country_conventions": int(counts.iloc[0])
        })
    return out

# Data shared by every permutation run in one process
_SHARED = {}

def _initPermutation(
    P: sparse.csr_array,
    cF: np.ndarray,
    alpha: float,
    trials: int,
    seed: int,
    c0: np.ndarray | None = None
) -> None:
    _SHARED.update(P=P, cF=cF, alpha=alpha, trials=trials, seed=seed, c0=c0)

# C_g of one permuted kernel, compared with C_F
def _permutationRecord(
    r: int,
    K: np.ndarray
) -> dict:
    P, cF = _SHARED["P"], _SHARED["cF"]
    A, stats = interestGraph(P, K, _SHARED["alpha"])
    labels, _ = infomapCommunities(
        A, directed=False, trials=_SHARED["trials"], seed=_SHARED["seed"]
    )
    labels = labels[:P.shape[0]]

    record = {
        "permutation": r,
        "AMI_geographic": float(adjusted_mutual_info_score(cF, labels)),
        "n_user_communities": int(np.unique(labels).size),
        "geographic_edges": int(stats["geographic_convention_edges"])
    }
    # Merge-split pair statistics of C_0 -> this C_g
    if _SHARED.get("c0") is not None:
        record.update(pairStatistics(_SHARED["c0"], labels, cF))

    return record
