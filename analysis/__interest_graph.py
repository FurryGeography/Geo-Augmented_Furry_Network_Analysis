"""User + convention interest network, without projecting to users and without cutting edges.

    A = [[0, P], [P.T, alpha * K~]]

Nodes 0..n-1 are users, n..n+m-1 are conventions. With alpha > 0 the network is no longer
bipartite (conventions link to each other), so it goes to ordinary weighted undirected
Infomap, not Infomap's bipartite flow mode.
"""
import numpy as np
from scipy import sparse

def interestGraph(
    P: sparse.csr_array,
    K: np.ndarray | None = None,
    alpha: float = 0.0
) -> tuple[sparse.csr_array, dict]:
    """
    User-convention edges: every observed mention, P[i, c] = 1 / number of conventions
    user i mentions. Convention-convention edges: K with the diagonal set to 0, rescaled so
    their total weight is alpha x the total user-convention weight. K None or alpha = 0
    gives the plain user-convention network A0.

    Returns the adjacency matrix (symmetric) and its sizes and weights.
    """
    if not np.isfinite(alpha) or alpha < 0:
        raise ValueError("alpha must be finite and >= 0.")

    P = sparse.csr_array(P, dtype=np.float64)
    n, m = P.shape
    K = np.zeros((m, m)) if K is None else np.asarray(K, dtype=np.float64).copy()
    if K.shape != (m, m):
        raise ValueError(f"K must be {m} x {m}, got {K.shape}.")
    if not np.isfinite(K).all() or (K < 0).any():
        raise ValueError("K must be finite and >= 0.")
    if not np.allclose(K, K.T, atol=1e-8):
        raise ValueError("K must be symmetric.")
    np.fill_diagonal(K, 0.0) # no convention links to itself

    # alpha = total convention-convention weight / total user-convention weight
    mentionWeight = float(P.sum())
    geoWeightRaw = float(np.triu(K, k=1).sum())
    if alpha > 0:
        if geoWeightRaw <= 0:
            raise ValueError("alpha > 0 but K has no convention-convention weight.")
        K *= alpha * mentionWeight / geoWeightRaw
    else:
        K.fill(0.0)

    A = sparse.block_array(
        [
            [sparse.csr_array((n, n), dtype=np.float64), P],
            [P.T.tocsr(), sparse.csr_array(K)]
        ],
        format="csr"
    )
    A.eliminate_zeros()

    upperK = np.triu(K, k=1)
    stats = {
        "total_nodes": int(n + m),
        "user_nodes": int(n),
        "convention_nodes": int(m),
        "user_convention_edges": int(P.nnz),
        "geographic_convention_edges": int(np.count_nonzero(upperK)),
        "total_undirected_edges": int(A.nnz // 2),
        "mention_weight_total_undirected": mentionWeight,
        "geo_weight_total_undirected": float(upperK.sum()),
        "actual_geo_to_mention_weight_ratio": float(upperK.sum() / mentionWeight),
        "isolated_users": int(np.count_nonzero(np.diff(A.indptr[:n + 1]) == 0))
    }

    return A, stats
