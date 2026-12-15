import os, warnings
import numpy as np
import pandas as pd
from scipy import sparse

from setting.mytype import PATHS
from read_database.constant import FOLDER as NETWORK_FOLDER, FILES as NETWORK_FILES

def loadNetwork(
    dataPath: PATHS,
    strict: bool = False,
    excludeCountries: list[str] | None = None,
    maxUsers: int | None = None
) -> tuple[pd.DataFrame, pd.DataFrame, sparse.csr_array, sparse.csr_array]:
    """
    Read Data/Network (from buildAnalysisSet) as matrices.

    strict=True uses B_strict (n_posts_strict > 0, bare abbreviations such as MFF left out).
    Only conventions with valid coordinates are kept, then only users who still mention one.
    excludeCountries: conventions in these countries (as in the country column, e.g. ["USA"])
        are left out too; users keep their other mentions (P is normalized over those) and
        F keeps only follows between the users left.
    maxUsers keeps the first maxUsers users: for testing the code only, not for results.

    Returns:
        users: uid, did; row i of P and F is users.iloc[i]
        conventions: conventions_vstar.csv rows; column a of P is conventions.iloc[a]
        P: users x conventions, row-normalized B (each user's mentions sum to 1)
        F: users x users, F[i, j] = 1 if i follows j
    """
    loadDir = os.path.join(dataPath, NETWORK_FOLDER)
    mentionColumn = "n_posts_strict" if strict else "n_posts"

    users = pd.read_parquet(
        os.path.join(loadDir, NETWORK_FILES.users),
        columns=["uid", "did"]
    )
    follows = pd.read_parquet(
        os.path.join(loadDir, NETWORK_FILES.follows),
        columns=["src_uid", "dst_uid"]
    )
    mentions = pd.read_parquet(
        os.path.join(loadDir, NETWORK_FILES.userConvention),
        columns=["uid", "conv_idx", mentionColumn]
    )
    conventions = pd.read_csv(
        os.path.join(loadDir, NETWORK_FILES.conventions),
        encoding="utf-8-sig"
    )

    # Conventions with valid coordinates
    conventions = conventions.drop_duplicates("conv_idx")
    for column in ("latitude", "longitude"):
        conventions[column] = pd.to_numeric(conventions[column], errors="coerce")
    conventions = conventions[
        conventions["latitude"].between(-90, 90)
        & conventions["longitude"].between(-180, 180)
    ]
    if excludeCountries:
        unknown = set(excludeCountries) - set(conventions["country"].dropna())
        if unknown:
            raise ValueError(f"No conventions in excludeCountries {sorted(unknown)}.")
        conventions = conventions[~conventions["country"].isin(excludeCountries)]

    # Users mentioning at least one of them
    mentions = mentions.loc[
        mentions[mentionColumn].fillna(0) > 0, ["uid", "conv_idx"]
    ].drop_duplicates()
    mentions = mentions[mentions["conv_idx"].isin(conventions["conv_idx"])]
    users = users.dropna(subset=["uid"]).drop_duplicates("uid")
    users = users[users["uid"].isin(mentions["uid"])].sort_values("uid").reset_index(drop=True)
    if maxUsers is not None:
        warnings.warn(
            f"maxUsers={maxUsers}: only the first {maxUsers} users are used. "
            "For testing the code only, not for results.",
            UserWarning,
            stacklevel=2
        )
        users = users.head(maxUsers).copy()
    mentions = mentions[mentions["uid"].isin(users["uid"])]
    conventions = conventions[
        conventions["conv_idx"].isin(mentions["conv_idx"])
    ].sort_values("conv_idx").reset_index(drop=True)
    if len(users) < 3 or len(conventions) < 2:
        raise ValueError("Too few users or conventions after filtering.")

    # uid / conv_idx -> row / column
    userPos = pd.Index(users["uid"])
    conventionPos = pd.Index(conventions["conv_idx"])
    nUsers, nConventions = len(users), len(conventions)

    # P = B with every row divided by its sum
    row = userPos.get_indexer(pd.Index(mentions["uid"]))
    col = conventionPos.get_indexer(pd.Index(mentions["conv_idx"]))
    if (row < 0).any() or (col < 0).any():
        raise ValueError("uid or conv_idx mapping failed.")
    B = sparse.coo_array(
        (np.ones(len(row), dtype=np.float32), (row, col)),
        shape=(nUsers, nConventions)
    ).tocsr()
    B.data[:] = 1
    rowSums = np.asarray(B.sum(axis=1)).ravel()
    P = sparse.csr_array(
        sparse.diags_array((1.0 / rowSums).astype(np.float32)) @ B,
        dtype=np.float32
    )

    # F, follows inside the kept users only
    src = userPos.get_indexer(pd.Index(follows["src_uid"]))
    dst = userPos.get_indexer(pd.Index(follows["dst_uid"]))
    keep = (src >= 0) & (dst >= 0) & (src != dst)
    F = sparse.coo_array(
        (np.ones(int(keep.sum()), dtype=np.float32), (src[keep], dst[keep])),
        shape=(nUsers, nUsers)
    ).tocsr()
    F.data[:] = 1

    return users, conventions, P, F
