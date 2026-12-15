import os
import numpy as np
import pandas as pd
import geopandas as gpd
from matplotlib.axes import Axes
from typing import Iterable

from __plot import NOTE_SIZE
from setting.mytype import PATHS
from analysis import loadNetwork
from .constant import FOLDER, FILES, FORMATS, FIG_SIZE, INK, BLUE, RED, LAND
from .__style import paperStyle, newFigure, saveFigure, saveCaptions, numberText, countryName
from .__text import text

# Equal Earth, equal-area world projection
PROJECTION = "EPSG:8857"

def conventionGeographyFigure(
    dataPath: PATHS,
    basemap: PATHS | None = None,
    topCountries: int = 10,
    labelConventions: Iterable[str] = (
        "Midwest FurFest", "Anthrocon", "Furry Weekend Atlanta",
        "ConFuzzled", "Eurofurence", "NordicFuzzCon"
    ),
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 1. Convention geography and unequal national representation; two figures.

    1a (fig1a_convention_map): map of the conventions (convention locations, not user locations);
       circle area is the number of users mentioning the convention.
    1b (fig1b_country_shares): per country, share of the conventions and share of the
       user-convention links (B), topCountries countries with the most links and the rest as one
       row; log scale, so equal distances are equal ratios.

    basemap: polygon file of the countries (any format geopandas reads); default the Natural
        Earth low-resolution countries shipped with pyogrio.
    labelConventions: conventions named on the map.
    figsize: __plot figure size ("D" 13 x 12 in by default).

    Saved to Data/Figure: fig1a_convention_map.<format>, fig1b_country_shares.<format>, titles and
    notes in figures.md; country_summary.csv (every country).
    Returns the country summary.
    """
    users, conventions, P, _ = loadNetwork(dataPath)
    conventions = conventions.copy()
    conventions["users"] = np.diff(P.tocsc().indptr)
    summary = _countrySummary(conventions, P, len(users))
    paperStyle()

    # 1a: map
    fig, ax = newFigure("D_2_3")
    world = gpd.read_file(basemap or _defaultBasemap())
    world = world[world["name"] != "Antarctica"] if "name" in world.columns else world
    world = world.to_crs(PROJECTION)
    world.plot(ax=ax, facecolor=LAND, edgecolor="black", linewidth=0.6)
    points = gpd.GeoSeries(
        gpd.points_from_xy(conventions["longitude"], conventions["latitude"]), crs="EPSG:4326"
    ).to_crs(PROJECTION)
    conventions["x"], conventions["y"] = points.x.to_numpy(), points.y.to_numpy()
    order = conventions.sort_values("users", ascending=False)
    ax.scatter(
        order["x"], order["y"], s=_area(order["users"]), color=BLUE, alpha=0.6,
        edgecolor="white", linewidth=1.0, zorder=3
    )
    for name in labelConventions:
        row = conventions[conventions["name"] == name]
        if len(row):
            _labelPoint(ax, row.iloc[0])
    xmin, ymin, xmax, ymax = world.total_bounds
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin + 0.08 * (ymax - ymin), ymax)
    ax.grid(False)
    ax.set_axis_off()
    for n in (100, 1000, 5000):
        ax.scatter([], [], s=_area(n), color=BLUE, alpha=0.6, edgecolor="white", label=f"{n:,}")
    # Size key under the map, in one row
    ax.legend(
        title=text("sizeLegend"), loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=3,
        fontsize=NOTE_SIZE, title_fontsize=NOTE_SIZE, borderpad=0.8, handletextpad=0.8,
        columnspacing=2.5
    )
    saveFigure(fig, dataPath, FILES.conventionMap, formats)

    # 1b: shares per country
    fig, ax = newFigure("D_1_3")
    rows = _shareRows(summary, topCountries)
    y = np.arange(len(rows))[::-1]
    for yi, (_, row) in zip(y, rows.iterrows()):
        ax.plot(
            [row["conventions_share"], row["links_share"]], [yi, yi],
            color="gray", linewidth=3, zorder=2
        )
    ax.scatter(
        rows["conventions_share"], y, s=320, color=RED, edgecolor="white", linewidth=1.5,
        zorder=3, label=text("conventionsShare")
    )
    ax.scatter(
        rows["links_share"], y, s=320, color=BLUE, edgecolor="white", linewidth=1.5,
        zorder=3, label=text("linksShare")
    )
    top = rows.iloc[0]
    for value, offset in ((top["conventions_share"], -1), (top["links_share"], 1)):
        ax.annotate(
            f"{value:.1f}%", (value, y[0]), xytext=(14 * offset, 0), textcoords="offset points",
            ha="left" if offset > 0 else "right", va="center", **numberText()
        )
    ax.set_xscale("log")
    ticks = [0.2, 0.5, 1, 2, 5, 10, 20, 50, 100]
    ax.set_xticks(ticks, [f"{t:g}" for t in ticks])
    ax.set_xticks([], minor=True)
    ax.set_xlim(0.15, 140)
    ax.set_yticks(y, rows["label"])
    ax.set_ylim(-0.7, len(rows) - 0.3)
    ax.set_xlabel(text("sharesAxis"))
    ax.set_ylabel(text("country"))
    ax.legend(loc="upper left", bbox_to_anchor=(0.005, 0.995))
    saveFigure(fig, dataPath, FILES.countryShares, formats)

    saveCaptions(dataPath, {
        FILES.conventionMap: (
            text("mapTitle", n=len(conventions), k=summary["country"].nunique()),
            text("mapNote")
        ),
        FILES.countryShares: (
            text("sharesTitle", n=len(conventions), m=int(summary["links"].sum())),
            text("sharesNote", top=topCountries)
        )
    })
    summary.to_csv(
        os.path.join(dataPath, FOLDER, FILES.countrySummary), index=False, encoding="utf-8-sig"
    )

    return summary

# Natural Earth countries shipped with pyogrio (public domain)
def _defaultBasemap() -> str:
    import pyogrio
    path = os.path.join(
        os.path.dirname(pyogrio.__file__), "tests", "fixtures",
        "naturalearth_lowres", "naturalearth_lowres.shp"
    )
    if not os.path.exists(path):
        raise FileNotFoundError("No basemap found; pass basemap= a countries polygon file.")
    return path

# Marker area in pt^2, proportional to the number of users (size "D")
def _area(users) -> np.ndarray:
    return 6 + 0.13 * np.asarray(users, dtype=float)

# Convention name beside its circle, with a thin leader (offsets in points)
def _labelPoint(
    ax: Axes,
    row: pd.Series
) -> None:
    offsets = {
        "Midwest FurFest": (-110, 70), "Anthrocon": (130, 10), "Furry Weekend Atlanta": (-120, -85),
        "ConFuzzled": (-110, 55), "Eurofurence": (125, -10), "NordicFuzzCon": (115, 30)
    }
    dx, dy = offsets.get(row["name"], (50, 35))
    ax.annotate(
        row["name"], (row["x"], row["y"]), xytext=(dx, dy), textcoords="offset points",
        ha="center", va="center", fontsize=NOTE_SIZE, color=INK, zorder=5,
        bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor="none", alpha=0.85),
        arrowprops=dict(arrowstyle="-", color="black", linewidth=1.0, shrinkA=0, shrinkB=4)
    )

# Conventions, users and user-convention links of every country
def _countrySummary(
    conventions: pd.DataFrame,
    P,
    nUsers: int
) -> pd.DataFrame:
    B = P.tocoo()
    country = conventions["country"].to_numpy(dtype=object)
    links = pd.DataFrame({"user": B.row, "country": country[B.col]})
    summary = pd.DataFrame({
        "conventions": conventions.groupby("country").size(),
        "users": links.groupby("country")["user"].nunique(),
        "links": links.groupby("country").size()
    }).fillna(0).astype(int)
    n = summary["conventions"]
    summary["same_country_pairs"] = n * (n - 1) // 2
    summary["conventions_share"] = 100 * n / n.sum()
    summary["users_share"] = 100 * summary["users"] / nUsers
    summary["links_share"] = 100 * summary["links"] / summary["links"].sum()
    summary["same_country_pairs_share"] = 100 * summary["same_country_pairs"] / summary["same_country_pairs"].sum()

    return (
        summary.sort_values("links", ascending=False)
        .rename_axis("country").reset_index()
    )

# The topCountries countries with the most links, the rest as one row
def _shareRows(
    summary: pd.DataFrame,
    topCountries: int
) -> pd.DataFrame:
    top = summary.head(topCountries).copy()
    top["label"] = top["country"].map(lambda c: countryName(str(c)))
    rest = summary.iloc[topCountries:]
    if len(rest):
        other = rest[["conventions", "links", "conventions_share", "links_share"]].sum()
        other["label"] = text("otherCountries", n=len(rest))
        top = pd.concat([top, other.to_frame().T], ignore_index=True)
    for column in ("conventions_share", "links_share"):
        top[column] = top[column].astype(float)

    return top
