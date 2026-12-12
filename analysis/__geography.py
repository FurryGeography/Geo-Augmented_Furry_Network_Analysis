"""Geographic kernels between conventions.

distance: K[a, b] = exp(-distance(a, b) / bandwidth)
country:  K[a, b] = 1 if a and b are in the same country, else 0 (control for the distance kernel)
Permutation nulls shuffle which convention sits at which location (permutedKernel).
"""
import numpy as np
import pandas as pd
from typing import Literal
from scipy import sparse

from setting.mytype import PATHS
from .constant import EARTH_KM

def geographyKernel(
    conventions: pd.DataFrame,
    bandwidthKm: float
) -> np.ndarray:
    if bandwidthKm <= 0:
        raise ValueError("bandwidthKm must be positive.")

    distance = _haversineMatrix(conventions[["latitude", "longitude"]].to_numpy())

    return np.exp(-distance / bandwidthKm).astype(np.float32)

def countryKernel(
    conventions: pd.DataFrame
) -> np.ndarray:
    """Same country only, no distance; conventions without a country link to nothing."""
    country = conventions["country"].to_numpy(dtype=object)
    known = pd.notna(country)
    same = (country[:, None] == country[None, :]) & known[:, None] & known[None, :]

    return same.astype(np.float32)

def popularityStrata(
    P: sparse.csr_array,
    strata: int
) -> tuple[np.ndarray, np.ndarray]:
    """
    Popularity stratum of every convention, for the popularity-stratified permutation.
    Conventions are ranked by their number of distinct mentioning users (columns of P with a
    non-zero entry; ties keep column order) and cut into `strata` groups of equal size
    (sizes differ by at most one); 0 = least mentioned.
    Returns (stratum, users) per convention.
    """
    users = np.diff(sparse.csc_array(P).indptr).astype(np.int64)
    if not 1 <= strata <= len(users):
        raise ValueError("strata must be between 1 and the number of conventions.")
    rank = np.empty(len(users), dtype=np.int64)
    rank[np.argsort(users, kind="stable")] = np.arange(len(users))

    return rank * strata // len(users), users

def permutedKernel(
    K: np.ndarray,
    conventions: pd.DataFrame,
    rng: np.random.Generator,
    mode: Literal["global", "within-country", "popularity-stratified"],
    strata: np.ndarray | None = None
) -> np.ndarray:
    """
    Shuffle which convention sits at which location; the set of locations stays the same.
    global: any convention can take any location; within-country: only within its country;
    popularity-stratified: only among conventions of the same popularity stratum (strata, from
    popularityStrata), so every stratum keeps its own set of locations and countries.
    """
    perm = np.arange(len(conventions))
    if mode == "global":
        perm = rng.permutation(perm)
    elif mode in ("within-country", "popularity-stratified"):
        if mode == "within-country":
            groups = conventions.groupby("country", dropna=False, sort=True).indices.values()
        else:
            if strata is None or len(strata) != len(conventions):
                raise ValueError("popularity-stratified needs one stratum per convention.")
            groups = [np.flatnonzero(strata == k) for k in np.unique(strata)]
        for idx in groups:
            idx = np.asarray(idx, dtype=np.int64)
            if len(idx) > 1:
                perm[idx] = rng.permutation(idx)
    else:
        raise ValueError("mode must be 'global', 'within-country' or 'popularity-stratified'.")

    return K[np.ix_(perm, perm)]

def alternativeKernel(
    conventions: pd.DataFrame,
    alternativeLocations: PATHS,
    bandwidthKm: float
) -> tuple[np.ndarray, int]:
    """
    K_g with some conventions moved to other coordinates.
    alternativeLocations: csv with convention_id, latitude, longitude.
    Returns the kernel and the number of conventions moved.
    """
    alternative = pd.read_csv(alternativeLocations, encoding="utf-8-sig")
    if not {"convention_id", "latitude", "longitude"}.issubset(alternative.columns):
        raise ValueError("alternativeLocations needs columns convention_id, latitude, longitude.")
    alternative = alternative.drop_duplicates("convention_id").set_index("convention_id")

    moved = conventions.copy()
    mask = moved["convention_id"].isin(alternative.index)
    ids = moved.loc[mask, "convention_id"]
    moved.loc[mask, "latitude"] = alternative.loc[ids, "latitude"].astype(float).to_numpy()
    moved.loc[mask, "longitude"] = alternative.loc[ids, "longitude"].astype(float).to_numpy()

    return geographyKernel(moved, bandwidthKm), int(mask.sum())

# Great-circle distance between every pair of points, km
def _haversineMatrix(
    latlon: np.ndarray
) -> np.ndarray:
    lat, lon = np.deg2rad(np.asarray(latlon, dtype=np.float64)).T
    dLat = lat[:, None] - lat[None, :]
    dLon = lon[:, None] - lon[None, :]
    a = (
        np.sin(dLat / 2) ** 2
        + np.cos(lat[:, None]) * np.cos(lat[None, :]) * np.sin(dLon / 2) ** 2
    )
    distance = 2 * EARTH_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
    np.fill_diagonal(distance, 0.0)

    return distance
