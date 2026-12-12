import numpy as np
from scipy import sparse

def infomapCommunities(
    A: sparse.csr_array,
    directed: bool,
    trials: int,
    seed: int
) -> tuple[np.ndarray, float]:
    """
    Two-level Infomap partition of a weighted graph.
    Returns one community label per row of A (isolated users included) and the codelength.
    """
    from infomap import Network, run

    n = A.shape[0]
    network = Network.from_scipy_sparse_matrix(A, directed=directed, weighted=True)
    for node in range(n): # isolated users are not in the links
        network.add_node(node)
    result = run(network, two_level=True, num_trials=trials, seed=seed)

    modules = result.modules()
    labels = np.array(
        [modules.get(i, n + i + 1) for i in range(n)], # a missing user gets its own label
        dtype=np.int32
    )

    return labels, float(result.codelength)

# Number of pairs among n users
def _pairs(n) -> int:
    n = np.asarray(n, dtype=np.int64)
    return int((n * (n - 1) // 2).sum())

def pairStatistics(
    before: np.ndarray,
    after: np.ndarray,
    following: np.ndarray
) -> dict:
    """
    User pairs of two partitions of the same users (C_0 -> C_g), with n_ab the users in a and b:
        retained: same community in both, N_retained = sum_ab C(n_ab, 2)
        split:    together before only, N_split = sum_a C(n_a, 2) - N_retained
        merged:   together after only, N_merged = sum_b C(n_b, 2) - N_retained
    and the share of each kind of pair whose two users are in the same following community.
    """
    import pandas as pd
    from sklearn.metrics import adjusted_mutual_info_score

    users = pd.DataFrame({"a": before, "b": after, "f": following})
    pairsA = _pairs(users.groupby("a").size())
    pairsB = _pairs(users.groupby("b").size())
    retained = _pairs(users.groupby(["a", "b"]).size())
    split, merged = pairsA - retained, pairsB - retained
    sameA = _pairs(users.groupby(["a", "f"]).size())
    sameB = _pairs(users.groupby(["b", "f"]).size())
    sameAB = _pairs(users.groupby(["a", "b", "f"]).size())

    return {
        "pairs_baseline": pairsA,
        "pairs_geographic": pairsB,
        "pairs_retained": retained,
        "pairs_split": split,
        "pairs_merged": merged,
        "retained_share": retained / pairsA,         # of the C_0 same-community pairs
        "split_share": split / pairsA,
        "merged_share": merged / pairsB,             # of the C_g same-community pairs
        "merged_to_split": merged / split if split else np.inf,
        "AMI_baseline_geographic": float(adjusted_mutual_info_score(before, after)),
        # share of pairs in the same following community (C_F)
        "same_following_all_pairs": _pairs(users.groupby("f").size()) / _pairs([len(users)]),
        "same_following_retained": sameAB / retained if retained else np.nan,
        "same_following_split": (sameA - sameAB) / split if split else np.nan,
        "same_following_merged": (sameB - sameAB) / merged if merged else np.nan
    }
