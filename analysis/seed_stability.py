import os
import numpy as np
import pandas as pd
from tqdm import tqdm
from itertools import combinations
from typing import Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from scipy import sparse
from sklearn.metrics import adjusted_mutual_info_score

from setting.mytype import PATHS
from .constant import FOLDER, FILES, ALPHA, SEED, STABILITY_TRIALS, STABILITY_SEEDS
from .load_network import loadNetwork
from .__geography import geographyKernel, countryKernel
from .__interest_graph import interestGraph
from .__community import infomapCommunities

def seedStability(
    dataPath: PATHS,
    runName: str = "seed_stability",
    seeds: Iterable[int] | None = None,
    trials: int = STABILITY_TRIALS,
    alpha: float = ALPHA,
    bandwidthsKm: Iterable[float] = (250.0, 500.0),
    country: bool = True,
    strict: bool = False,
    workers: int = 1,
    showProgress: bool = True
) -> pd.DataFrame:
    """
    Are AMI and ΔAMI of the observed networks stable across Infomap random seeds?
    (no permutations; the AMI differences between models are small, so they should not
    depend on one Infomap run)

    For every seed, with `trials` Infomap trials per network:
        C_F of the following network F,
        C_0 of A0 (baseline),
        C_g of Ag for the distance kernel at every bandwidth in bandwidthsKm and,
        with country=True, for the country-only kernel (all with the same alpha).
    AMI is taken with C_F of the same seed; ΔAMI = AMI(C_F, C_g) - AMI(C_F, C_0) of the same seed.

    seeds: default SEED, SEED + 1, ..., STABILITY_SEEDS seeds.
    workers: seeds run in parallel in this many processes (F with 100 trials takes about
        7 min per seed).

    Saved to Data/Analysis/<runName>:
        seed_results.csv: one row per seed and network
        seed_summary.csv: per network, mean / sd / min / max over seeds, share of seeds with
            ΔAMI > 0 and share of seeds where the network has the highest AMI
        partition_agreement.csv: per network, AMI between the partitions of two seeds
            (how reproducible the Infomap partition itself is)
    Returns seed_summary.
    """
    seeds = list(range(SEED, SEED + STABILITY_SEEDS)) if seeds is None else [int(s) for s in seeds]
    if len(seeds) < 2 or len(set(seeds)) != len(seeds):
        raise ValueError("Give at least 2 different seeds.")
    if trials < 1 or workers < 1:
        raise ValueError("trials and workers must be >= 1.")

    saveDir = os.path.join(dataPath, FOLDER, runName)
    os.makedirs(saveDir, exist_ok=True)

    users, conventions, P, F = loadNetwork(dataPath, strict)

    # Interest networks: A0, then Ag for every kernel
    kernels = {"baseline": None}
    for bandwidthKm in bandwidthsKm:
        kernels[f"distance_{bandwidthKm:g}km"] = geographyKernel(conventions, bandwidthKm)
    if country:
        kernels["country"] = countryKernel(conventions)

    # seed -> {network: (user labels, codelength)}
    partitions = {}
    with tqdm(
        total=len(seeds), desc=f"Seed stability | {trials} trials", unit="seed",
        disable=not showProgress
    ) as bar:
        if workers == 1:
            for seed in seeds:
                partitions[seed] = _seedPartitions(P, F, kernels, alpha, seed, trials)
                bar.update(1)
        else:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                futures = {
                    pool.submit(_seedPartitions, P, F, kernels, alpha, seed, trials): seed
                    for seed in seeds
                }
                for future in as_completed(futures):
                    partitions[futures[future]] = future.result()
                    bar.update(1)

    # One row per seed and network
    networks = ["following"] + list(kernels)
    rows = []
    for seed in seeds:
        cF = partitions[seed]["following"][0]
        ami0 = _ami(cF, partitions[seed]["baseline"][0])
        for network in networks:
            labels, codelength = partitions[seed][network]
            ami = None if network == "following" else _ami(cF, labels)
            rows.append({
                "seed": seed,
                "network": network,
                "trials": trials,
                "n_user_communities": int(np.unique(labels).size),
                "codelength": codelength,
                "AMI": ami,
                "delta_AMI": None if network in ("following", "baseline") else ami - ami0
            })
    results = pd.DataFrame(rows)
    results.to_csv(os.path.join(saveDir, FILES.seedResults), index=False)

    # Summary over seeds
    interest = results[results["network"] != "following"]
    best = interest.loc[interest.groupby("seed")["AMI"].idxmax(), "network"]
    summary = results.groupby("network", sort=False).agg(
        seeds=("seed", "size"),
        AMI_mean=("AMI", "mean"),
        AMI_sd=("AMI", "std"),
        AMI_min=("AMI", "min"),
        AMI_max=("AMI", "max"),
        delta_AMI_mean=("delta_AMI", "mean"),
        delta_AMI_sd=("delta_AMI", "std"),
        delta_AMI_min=("delta_AMI", "min"),
        delta_AMI_max=("delta_AMI", "max"),
        delta_AMI_positive_share=("delta_AMI", lambda x: (x > 0).mean() if x.notna().any() else None),
        n_user_communities_mean=("n_user_communities", "mean"),
        n_user_communities_min=("n_user_communities", "min"),
        n_user_communities_max=("n_user_communities", "max"),
        codelength_mean=("codelength", "mean"),
        codelength_sd=("codelength", "std")
    )
    summary["highest_AMI_share"] = [
        None if network == "following" else float((best == network).mean())
        for network in summary.index
    ]
    summary.insert(1, "trials", trials)
    summary.to_csv(os.path.join(saveDir, FILES.seedSummary))

    # Same network, two seeds: how similar are the partitions?
    agreement = []
    for network in networks:
        values = [
            _ami(partitions[a][network][0], partitions[b][network][0])
            for a, b in combinations(seeds, 2)
        ]
        agreement.append({
            "network": network,
            "trials": trials,
            "seed_pairs": len(values),
            "AMI_between_seeds_mean": float(np.mean(values)),
            "AMI_between_seeds_min": float(np.min(values))
        })
    agreement = pd.DataFrame(agreement)
    agreement.to_csv(os.path.join(saveDir, FILES.partitionAgreement), index=False)

    print(f"{len(seeds)} seeds, {trials} Infomap trials per network, alpha = {alpha}")
    print(summary[[
        "AMI_mean", "AMI_sd", "delta_AMI_mean", "delta_AMI_sd",
        "delta_AMI_min", "delta_AMI_max", "delta_AMI_positive_share", "highest_AMI_share"
    ]].round(4).to_string())

    return summary

# Infomap partitions (user nodes only) of F and of every interest network, for one seed
def _seedPartitions(
    P: sparse.csr_array,
    F: sparse.csr_array,
    kernels: dict,
    alpha: float,
    seed: int,
    trials: int
) -> dict:
    n = P.shape[0]
    partitions = {"following": infomapCommunities(F, directed=True, trials=trials, seed=seed)}
    for network, K in kernels.items():
        A, _ = interestGraph(P, K, 0.0 if K is None else alpha)
        labels, codelength = infomapCommunities(A, directed=False, trials=trials, seed=seed)
        partitions[network] = (labels[:n], codelength)

    return partitions

def _ami(a: np.ndarray, b: np.ndarray) -> float:
    return float(adjusted_mutual_info_score(a, b))
