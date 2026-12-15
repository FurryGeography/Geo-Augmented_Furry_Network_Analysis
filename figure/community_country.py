import os
import numpy as np
import pandas as pd
from matplotlib.colors import Normalize
from typing import Iterable

from __plot import plt, TICK_SIZE
from setting.mytype import PATHS
from analysis import loadNetwork
from analysis.constant import FOLDER as ANALYSIS_FOLDER, FILES as ANALYSIS_FILES
from .constant import FOLDER, FILES, FORMATS, FIG_SIZE, INK, HEATMAP_CMAP
from .__style import paperStyle, saveFigure, saveCaptions, numberText, countryName
from .__text import text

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
    M[np.arange(len(conventions)), countries.get_indexer(pd.Index(conventions["country"]))] = 1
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
    Right of the rows: community sizes (users). One axes and its colour key (a plain bar, values
    beyond +-limit in the end colours). Gaps between the groups of rows and before the pooled
    column are space in the grid: all cells have the same size. Text: axis labels LABEL_SIZE,
    tick labels TICK_SIZE, numbers NOTE_SIZE.

    figsize: name of a FIG_SIZE of __plot ("D" 13 x 12 in by default).

    Saved to Data/Figure: fig2_community_country.<format>, title and notes in figures.md;
    community_country_interest.csv. Returns the plotted matrix
    (enrichment, NaN where blank).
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
    enrichment = pd.DataFrame(
        np.log2((observed + smoothing) / (expected + smoothing)),
        index=observed.index,
        columns=observed.columns
    )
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
            "communityLabel", rank=r,
            country=_shortName(major[r]), share=100 * share.loc[r, major[r]]
        )
        for r in order
    ]
    nOther = overall.size - len(columns)
    columnLabels = [_shortName(c) for c in columns] + [text("otherCountries", n=nOther)]

    paperStyle()
    fig, ax = plt.figure("SINGLE")

    # Heatmap. Gaps before the "other countries" column and between the groups of rows (same
    # leading country) are space in the grid, so that every cell has the same size
    nRows, nCols = enrichment.shape
    xEdges, xCell = _grid(nCols, [nCols - 1])
    yEdges, yCell = _grid(nRows, [i for i in range(1, nRows) if major.iloc[i] != major.iloc[i - 1]])
    values = np.ma.masked_invalid(enrichment.to_numpy())
    grid = np.ma.masked_all((len(yEdges) - 1, len(xEdges) - 1))
    grid[np.ix_(yCell, xCell)] = values.clip(-limit, limit)
    mesh = ax.pcolormesh(
        xEdges, yEdges, grid, cmap=HEATMAP_CMAP, norm=Normalize(-limit, limit),
        edgecolors="white", linewidth=1.5
    )
    x, y = xEdges[xCell] + 0.5, yEdges[yCell] + 0.5
    for i in range(nRows):
        for j in range(nCols):
            if not np.ma.is_masked(values[i, j]):
                ax.text(
                    x[j], y[i], _ratioText(values[i, j]), ha="center", va="center",
                    **numberText(color="white" if abs(values[i, j]) > 2.2 else INK)
                )
    ax.grid(False)
    ax.set_xlim(0, xEdges[-1])
    ax.set_ylim(yEdges[-1], 0)
    ax.set_xticks(x, columnLabels)
    ax.set_yticks(y, labels)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.xaxis.set_ticks_position("top")
    ax.xaxis.set_label_position("top")
    for label in ax.get_xticklabels():
        label.set(rotation=40, ha="left", rotation_mode="anchor")
    ax.set_xlabel(text("countryAxis"), labelpad=12)
    ax.set_ylabel(text("communityAxis"))

    # Community sizes, as a column of numbers right of the heatmap, headed like the columns
    usersX = xEdges[-1] + 0.25
    for yi, value in zip(y, sizes.loc[order].to_numpy()):
        ax.text(usersX, yi, f"{value:,}", ha="left", va="center", clip_on=False, **numberText())
    tickPad = plt.plt.rcParams["xtick.major.pad"]
    ax.annotate(
        text("users"), (usersX + 0.5, 0), xytext=(0, tickPad), textcoords="offset points",
        ha="left", va="bottom", rotation=40, rotation_mode="anchor", fontsize=TICK_SIZE,
        color=INK, annotation_clip=False
    )

    # Colour key: a plain bar under the heatmap
    bar = fig.colorbar(mesh, ax=ax, location="bottom", fraction=0.035, pad=0.03, aspect=35, shrink=0.9)
    ticks = np.arange(-limit, limit + 1, 2 if limit >= 4 else 1)
    bar.set_ticks(ticks.tolist(), labels=[_ratioLabel(t) for t in ticks])
    bar.ax.tick_params(length=4)
    bar.set_label(text("enrichment"))

    saveFigure(fig, dataPath, FILES.communityCountry, formats)
    saveCaptions(dataPath, {
        FILES.communityCountry: (
            text("communityTitle"),
            text(
                "communityNote", top=topCommunities, k=topCountries,
                low=_ratioLabel(-limit), high=_ratioLabel(limit), n=minSupport
            )
        )
    })

    return enrichment.rename(columns={other: f"Other {nOther}"})

# Edges of n cells of width 1 in a row, with a gap (GAP cells wide) before each index in breaks;
# and the position of every cell among the cells between the edges (gaps are cells too, left empty)
def _grid(
    n: int,
    breaks: list[int],
    gap: float = 0.3
) -> tuple[np.ndarray, np.ndarray]:
    edges, cells = [0.0], []
    for i in range(n):
        if i in breaks:
            edges.append(edges[-1] + gap)
        cells.append(len(edges) - 1)
        edges.append(edges[-1] + 1)

    return np.array(edges), np.array(cells)

# Country name for the row and column labels (short English names as in the data)
def _shortName(country: str) -> str:
    if country == "Other":
        return "Other"
    return country if len(country) <= 9 else countryName(country)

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
