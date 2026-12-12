import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from typing import Iterable

from setting.mytype import PATHS
from analysis import loadNetwork
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from .constant import FOLDER, FILES, FORMATS, WIDTH_IN, NOTE_SIZE, INK, SLATE, HEATMAP_CMAP
from .__style import paperStyle, saveFigure, numberText, countryName
from .__text import LANGUAGE, text

def communityCountryInterest(
    dataPath: PATHS,
    runName: str = "country_global",
    smoothing: float = 1.0,
    minSupport: float = 5.0
) -> pd.DataFrame:
    """
    Convention-country interest of every following community (C_F, found on the directed
    following network only, so countries are not built into the communities).

    q_uc = share of the conventions user u mentions that are in country c (sums to 1 per user)
    P(c | g) = mean of q_uc over the N_g users of community g; P(c) = mean over all users.
    Enrichment E_gc = log2(P(c | g) / P(c)) = log2(O_gc / X_gc), with O_gc = sum of q_uc over g
    (observed interest, in users) and X_gc = N_g P(c) (expected interest); smoothed as
    log2((O_gc + smoothing) / (X_gc + smoothing)).
    shown: max(O_gc, X_gc) >= minSupport, i.e. enough interest observed (for E > 0) or expected
    (for E < 0) to say anything; other cells are left blank in Figure 2.

    runName: Data/Analysis/<runName>/user_communities.csv, the following_community column.

    Saved to Data/Figure/community_country_interest.csv, one row per community x country.
    """
    users, conventions, P, _ = loadNetwork(dataPath)
    communities = pd.read_csv(
        os.path.join(dataPath, ANALYSIS_FOLDER, runName, ANALYSIS_FILES.communities),
        usecols=["uid", "following_community"]
    )
    g = users[["uid"]].merge(communities, on="uid", how="left")["following_community"]
    if g.isna().any():
        raise ValueError(f"{int(g.isna().sum())} users have no following community in {runName}.")
    g = g.to_numpy()

    # q_uc: P summed over the conventions of every country
    countries = pd.Index(sorted(conventions["country"].unique()))
    M = np.zeros((len(conventions), len(countries)))
    M[np.arange(len(conventions)), countries.get_indexer(conventions["country"])] = 1
    q = pd.DataFrame(P @ M, columns=countries)

    size = pd.Series(g).value_counts()
    observed = q.groupby(g).sum().loc[size.index]
    overall = q.mean()
    expected = pd.DataFrame(np.outer(size, overall), index=size.index, columns=countries)

    interest = pd.DataFrame({
        "following_community": np.repeat(size.index.to_numpy(), len(countries)),
        "community_rank": np.repeat(np.arange(1, len(size) + 1), len(countries)),
        "community_users": np.repeat(size.to_numpy(), len(countries)),
        "country": np.tile(countries.to_numpy(), len(size)),
        "observed_interest": observed.to_numpy().ravel(),
        "expected_interest": expected.to_numpy().ravel(),
        "overall_share": np.tile(overall.to_numpy(), len(size))
    })
    interest["mean_interest_share"] = interest["observed_interest"] / interest["community_users"]
    interest["enrichment"] = np.log2(
        (interest["observed_interest"] + smoothing) / (interest["expected_interest"] + smoothing)
    )
    interest["shown"] = interest[["observed_interest", "expected_interest"]].max(axis=1) >= minSupport

    saveDir = os.path.join(dataPath, FOLDER)
    os.makedirs(saveDir, exist_ok=True)
    interest.to_csv(
        os.path.join(saveDir, FILES.communityCountryInterest), index=False, encoding="utf-8-sig"
    )

    return interest

def communityCountryFigure(
    dataPath: PATHS,
    language: LANGUAGE = "en",
    runName: str = "country_global",
    topCommunities: int = 20,
    topCountries: int = 12,
    smoothing: float = 1.0,
    minSupport: float = 5.0,
    limit: float = 4.0,
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 2. Following communities and their convention-country interest.

    Rows: the topCommunities largest following communities (C1 = largest), grouped by the country
    holding most of their interest (in column order), then by size; the label gives that
    country and its share. Columns: the topCountries countries with the most interest overall,
    then all other countries as one column. Colour: enrichment E_gc (communityCountryInterest),
    RdBu_r clipped to +-limit (log2); every cell is annotated with P(c | g) / P(c).
    Right: community sizes.

    language: "en" or "zh".

    Saved to Data/Figure: <language>/fig2_community_country.<format>, community_country_interest.csv.
    Returns the plotted matrix (enrichment, NaN where blank).
    """
    interest = communityCountryInterest(dataPath, runName, smoothing, minSupport)

    # Columns: top countries + the rest together
    overall = interest.drop_duplicates("country").set_index("country")["overall_share"]
    columns = overall.sort_values(ascending=False).index[:topCountries].tolist()
    other = "Other"
    rows = interest[interest["community_rank"] <= topCommunities].copy()
    rows["column"] = rows["country"].where(rows["country"].isin(columns), other)
    cell = rows.groupby(["community_rank", "column"])[["observed_interest", "expected_interest"]].sum()
    observed = cell["observed_interest"].unstack()[columns + [other]]
    expected = cell["expected_interest"].unstack()[columns + [other]]
    enrichment = np.log2((observed + smoothing) / (expected + smoothing))
    enrichment = enrichment.where(np.maximum(observed, expected) >= minSupport)

    # Rows: by the country holding most of the interest, then by size
    sizes = rows.drop_duplicates("community_rank").set_index("community_rank")["community_users"]
    share = observed.div(sizes, axis=0)
    major = share.idxmax(axis=1)
    order = sorted(
        enrichment.index,
        key=lambda r: ((columns + [other]).index(major[r]), -sizes[r])
    )
    enrichment, share, major = enrichment.loc[order], share.loc[order], major.loc[order]
    labels = [
        text(
            "communityLabel", language, rank=r,
            country=_shortName(major[r], language), share=100 * share.loc[r, major[r]]
        )
        for r in order
    ]
    nOther = overall.size - len(columns)
    columnLabels = [countryName(c, language) for c in columns] + [text("otherCountries", language, n=nOther)]

    paperStyle(language)
    fig = plt.figure(figsize=(WIDTH_IN, 5.4))
    grid = fig.add_gridspec(
        2, 2, width_ratios=[5.2, 1.0], height_ratios=[1, 0.028], wspace=0.04, hspace=0.1
    )

    # Heatmap
    ax = fig.add_subplot(grid[0, 0])
    norm = Normalize(-limit, limit)
    values = np.ma.masked_invalid(enrichment.to_numpy())
    mesh = ax.pcolormesh(
        values.clip(-limit, limit), cmap=HEATMAP_CMAP, norm=norm, edgecolors="white", linewidth=0.6
    )
    nRows, nCols = values.shape
    for i in range(nRows):
        for j in range(nCols):
            if not values.mask[i, j]:
                ax.text(
                    j + 0.5, i + 0.5, _ratioText(values[i, j]), ha="center", va="center",
                    **numberText(fontsize=NOTE_SIZE - 0.5,
                                 color="white" if abs(values[i, j]) > 2.2 else INK)
                )
    # Wider gaps: before the "other countries" column and between the groups of rows
    ax.axvline(nCols - 1, color="white", linewidth=4)
    for i in range(1, nRows):
        if major.iloc[i] != major.iloc[i - 1]:
            ax.axhline(i, color="white", linewidth=6)
    ax.grid(False)
    ax.set_xlim(0, nCols)
    ax.set_ylim(nRows, 0)
    ax.set_xticks(np.arange(nCols) + 0.5, columnLabels)
    ax.set_yticks(np.arange(nRows) + 0.5, labels)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.xaxis.set_ticks_position("top")
    ax.xaxis.set_label_position("top")
    plt.setp(ax.get_xticklabels(), rotation=40, ha="left", rotation_mode="anchor")
    ax.set_xlabel(text("countryAxis", language), labelpad=6)
    ax.set_ylabel(text("communityAxis", language))

    # Community sizes
    axSize = fig.add_subplot(grid[0, 1], sharey=ax)
    n = sizes.loc[order].to_numpy()
    axSize.barh(np.arange(nRows) + 0.5, n, height=0.6, color=SLATE)
    for i, value in enumerate(n):
        axSize.text(value, i + 0.5, f" {value:,}", va="center", ha="left", **numberText(fontsize=NOTE_SIZE))
    axSize.set_xlim(0, n.max() * 1.5)
    axSize.tick_params(axis="y", left=False, labelleft=False)
    axSize.set_xticks([])
    axSize.grid(False)
    for spine in axSize.spines.values():
        spine.set_visible(False)
    axSize.xaxis.set_label_position("top")
    axSize.set_xlabel(text("users", language), labelpad=6)

    # Colour key
    axKey = fig.add_subplot(grid[1, 0])
    bar = fig.colorbar(mesh, cax=axKey, orientation="horizontal", extend="both")
    ticks = np.arange(-limit, limit + 1, 2 if limit >= 4 else 1)
    bar.set_ticks(ticks, labels=[_ratioLabel(t) for t in ticks])
    bar.outline.set_visible(False)
    bar.ax.tick_params(length=2)
    bar.set_label(text("enrichment", language, n=minSupport), fontweight=plt.rcParams["axes.labelweight"])

    saveFigure(fig, dataPath, FILES.communityCountry, formats, language)
    plt.show()

    return enrichment.rename(columns={other: f"Other {nOther}"})

# Country name for the row labels (short English names as in the data)
def _shortName(
    country: str,
    language: LANGUAGE
) -> str:
    if country == "Other":
        return "其他" if language == "zh" else "Other"
    if language == "zh":
        return countryName(country, language)
    return country if len(country) <= 9 else countryName(country, language)

# log2 enrichment -> ratio as written in a cell
def _ratioText(log2Value: float) -> str:
    ratio = 2 ** log2Value
    if ratio >= 9.95:
        return f"{ratio:.0f}"
    if ratio >= 0.095:
        return f"{ratio:.1f}"
    return f"{ratio:.2f}"

# 2 -> "4×", -2 -> "1/4×"
def _ratioLabel(log2Value: float) -> str:
    if log2Value == 0:
        return "1×"
    value = 2 ** abs(log2Value)
    return f"{value:g}×" if log2Value > 0 else f"1/{value:g}×"
