import os, json
import numpy as np
import pandas as pd
from tqdm import tqdm
from typing import Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from scipy import sparse
from sklearn.metrics import adjusted_mutual_info_score

from setting.mytype import PATHS
from .constant import FOLDER, FILES, TRIALS, SEED
from .load_network import loadNetwork
from .__geography import geographyKernel, countryKernel
from .__interest_graph import interestGraph
from .__community import infomapCommunities, pairStatistics

# Geographic layers checked: label -> kernel, bandwidth, excluded countries and the formal run whose
# C_F and C_0 are reused (same network, seed and trials)
ALPHA_LAYERS = {
    "Distance, 250 km": dict(kernel="distance", bandwidthKm=250.0, excludeCountries=None,
                             reference="bandwidth_250_global"),
    "Distance, 500 km": dict(kernel="distance", bandwidthKm=500.0, excludeCountries=None,
                             reference="bandwidth_500_within_country"),
    "Country only": dict(kernel="country", bandwidthKm=None, excludeCountries=None,
                         reference="country_global"),
    "Country only, US conventions excluded": dict(kernel="country", bandwidthKm=None,
                                                  excludeCountries=["USA"], reference="country_global_no_USA")
}
ALPHAS = (0.10, 0.25, 0.50)

def alphaSensitivity(
    dataPath: PATHS,
    runName: str = "alpha_sensitivity",
    alphas: Iterable[float] = ALPHAS,
    layers: dict[str, dict] = ALPHA_LAYERS,
    workers: int = 1,
    showProgress: bool = True
) -> pd.DataFrame:
    """
    Does the result depend on alpha, the weight of the geographic layer? Observed networks only
    (no permutations): a first look at the structure before deciding on randomization tests.

    For every layer and alpha, C_g of Ag = [[0, P], [P.T, alpha * K~]] is found again with the
    Infomap settings of the layer's reference run (seed, trials); C_F and C_0 do not depend on alpha
    and are read from the reference run's user_communities.csv (its settings, network and user
    order are checked). At the reference run's own alpha, C_g must equal the reference C_g
    (reference_AMI = 1).

    Per layer and alpha: geographic edges, communities of C_0 and C_g, codelength, AMI(C_F, C_0),
    AMI(C_F, C_g), ΔAMI, and the merge-split pair statistics of C_0 -> C_g (retained / merged /
    split shares, merged ÷ split, share of merged and split pairs in the same C_F community,
    AMI(C_0, C_g); see communityMergeSplit).

    workers: networks run in this many processes (about 1 min each with 100 trials).

    Saved to Data/Analysis/<runName>: alpha_sensitivity.csv (one row per layer and alpha) and
    alpha_communities.csv (C_g of every user, layer and alpha). Returns the first.
    """
    alphas = sorted({float(a) for a in alphas})
    if not alphas or min(alphas) <= 0 or workers < 1:
        raise ValueError("alphas must be > 0 and workers >= 1.")
    saveDir = os.path.join(dataPath, FOLDER, runName)
    os.makedirs(saveDir, exist_ok=True)

    # Network, kernel, C_F and C_0 of every layer
    setups, jobs = {}, []
    for layer, setting in layers.items():
        reference = _referenceRun(dataPath, setting)
        users, conventions, P, _ = loadNetwork(dataPath, excludeCountries=setting["excludeCountries"])
        communities = pd.read_csv(os.path.join(dataPath, FOLDER, setting["reference"], FILES.communities))
        if not np.array_equal(communities["uid"].to_numpy(), users["uid"].to_numpy()):
            raise ValueError(f"The users of {setting['reference']} are not those of the network.")
        K = (geographyKernel(conventions, setting["bandwidthKm"]) if setting["kernel"] == "distance"
             else countryKernel(conventions))
        setups[layer] = {
            "users": users, "P": P, "reference": reference,
            "cF": communities["following_community"].to_numpy(),
            "c0": communities["baseline_interest_community"].to_numpy(),
            "cgReference": communities["geographic_interest_community"].to_numpy()
        }
        jobs += [(layer, alpha, P, K, int(reference["infomap_trials"]), int(reference["seed"])) for alpha in alphas]

    # C_g for every layer and alpha
    found = {}
    with tqdm(total=len(jobs), desc="Alpha sensitivity", unit="network", disable=not showProgress) as bar:
        if workers == 1:
            for job in jobs:
                found[job[:2]] = _geographicCommunities(*job[1:])
                bar.update(1)
        else:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(_geographicCommunities, *job[1:]): job[:2] for job in jobs}
                for future in as_completed(futures):
                    found[futures[future]] = future.result()
                    bar.update(1)

    rows, labels = [], []
    for layer, alpha in sorted(found, key=lambda k: (list(layers).index(k[0]), k[1])):
        s = setups[layer]
        cg, codelength, stats = found[(layer, alpha)]
        cF, c0 = s["cF"], s["c0"]
        ami0, amiG = _ami(cF, c0), _ami(cF, cg)
        atReference = np.isclose(alpha, float(s["reference"]["alpha"]))
        rows.append({
            "model": layer, "alpha": alpha, "reference_run": layers[layer]["reference"],
            "users": int(len(cg)), "conventions": int(s["P"].shape[1]),
            "geographic_edges": int(stats["geographic_convention_edges"]),
            "baseline_communities": int(np.unique(c0).size),
            "geographic_communities": int(np.unique(cg).size),
            "codelength": codelength,
            "AMI_baseline": ami0, "AMI_geographic": amiG, "delta_AMI": amiG - ami0,
            **pairStatistics(c0, cg, cF),
            "reference_AMI": _ami(s["cgReference"], cg) if atReference else np.nan
        })
        labels.append(pd.DataFrame({
            "model": layer, "alpha": alpha, "uid": s["users"]["uid"].to_numpy(), "geographic_community": cg
        }))
    result = pd.DataFrame(rows)
    result.to_csv(os.path.join(saveDir, FILES.alphaSensitivity), index=False)
    pd.concat(labels, ignore_index=True).to_csv(os.path.join(saveDir, FILES.alphaCommunities), index=False)

    check = result["reference_AMI"].dropna()
    if (check < 1 - 1e-9).any():
        print(f"Warning: at the reference alpha C_g differs from the reference run (AMI {check.min():.6f}).")
    print(result[[
        "model", "alpha", "geographic_communities", "AMI_geographic", "delta_AMI", "retained_share",
        "merged_to_split", "same_following_merged", "AMI_baseline_geographic"
    ]].round(4).to_string(index=False))

    return result

# Settings of the reference run, checked against the layer
def _referenceRun(
    dataPath: PATHS,
    setting: dict
) -> dict:
    with open(os.path.join(dataPath, FOLDER, setting["reference"], FILES.summary), encoding="utf-8") as f:
        s = json.load(f)
    excluded = sorted(setting["excludeCountries"] or [])
    if (
        s.get("debug_sample") or s["strict_mentions"] or s["kernel"] != setting["kernel"]
        or sorted(s.get("excluded_countries") or []) != excluded
        or (setting["kernel"] == "distance" and not np.isclose(s["bandwidth_km"], setting["bandwidthKm"]))
    ):
        raise ValueError(f"{setting['reference']} is not a run of this layer.")
    if int(s["infomap_trials"]) != TRIALS or int(s["seed"]) != SEED:
        print(f"Note: {setting['reference']} uses {s['infomap_trials']} trials, seed {s['seed']}; reused as is.")

    return s

# C_g (user nodes) of one geographic layer and alpha
def _geographicCommunities(
    alpha: float,
    P: sparse.csr_array,
    K: np.ndarray,
    trials: int,
    seed: int
) -> tuple[np.ndarray, float, dict]:
    A, stats = interestGraph(P, K, alpha)
    labels, codelength = infomapCommunities(A, directed=False, trials=trials, seed=seed)

    return labels[:P.shape[0]], codelength, stats

def _ami(a: np.ndarray, b: np.ndarray) -> float:
    return float(adjusted_mutual_info_score(a, b))
