import os
import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
from typing import Iterable

from setting.mytype import PATHS
from analysis import loadNetwork
from .constant import FOLDER, FILES, FORMATS, WIDTH_IN, NOTE_SIZE, INK, BLUE, RED, LAND
from .__style import paperStyle, saveFigure, panelHeading, numberText, countryName
from .__text import LANGUAGE, text

# Equal Earth, equal-area world projection
PROJECTION = "EPSG:8857"

def conventionGeographyFigure(
    dataPath: PATHS,
    language: LANGUAGE = "en",
    basemap: PATHS | None = None,
    topCountries: int = 10,
    labelConventions: Iterable[str] = (
        "Midwest FurFest", "Anthrocon", "Furry Weekend Atlanta",
        "ConFuzzled", "Eurofurence", "NordicFuzzCon"
    ),
    formats: Iterable[str] = FORMATS
) -> pd.DataFrame:
    """
    Figure 1. Convention geography and unequal national representation.

    a: map of the conventions (convention locations, not user locations); circle area is the
       number of users mentioning the convention.
    b: per country, share of the conventions and share of the user-convention links (B),
       topCountries countries with the most links and the rest as one row; log scale, so equal
       distances are equal ratios.

    language: "en" or "zh" (text of the figure; convention names stay in English).
    basemap: polygon file of the countries (any format geopandas reads); default the Natural
        Earth low-resolution countries shipped with pyogrio.
    labelConventions: conventions named on the map.

    Saved to Data/Figure: <language>/fig1_convention_geography.<format>, country_summary.csv
    (every country). Returns the country summary.
    """
    users, conventions, P, _ = loadNetwork(dataPath)
    conventions = conventions.copy()
    conventions["users"] = np.diff(P.tocsc().indptr)
    summary = _countrySummary(conventions, P, len(users))

    paperStyle(language)
    fig = plt.figure(figsize=(WIDTH_IN, 6.1))
    grid = fig.add_gridspec(2, 1, height_ratios=[3.3, 2.3], hspace=0.14)

    # a: map
    ax = fig.add_subplot(grid[0])
    world = gpd.read_file(basemap or _defaultBasemap())
    world = world[world["name"] != "Antarctica"] if "name" in world.columns else world
    world = world.to_crs(PROJECTION)
    world.plot(ax=ax, facecolor=LAND, edgecolor="black", linewidth=0.3)
    points = gpd.GeoSeries(
        gpd.points_from_xy(conventions["longitude"], conventions["latitude"]), crs="EPSG:4326"
    ).to_crs(PROJECTION)
    conventions["x"], conventions["y"] = points.x.to_numpy(), points.y.to_numpy()
    order = conventions.sort_values("users", ascending=False)
    ax.scatter(
        order["x"], order["y"], s=_area(order["users"]), color=BLUE, alpha=0.6,
        edgecolor="white", linewidth=0.4, zorder=3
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
    panelHeading(
        ax, "a", text("mapTitle", language, n=len(conventions), k=summary["country"].nunique()), y=1.04
    )
    # Size key
    for n in (100, 1000, 5000):
        ax.scatter([], [], s=_area(n), color=BLUE, alpha=0.6, edgecolor="white", label=f"{n:,}")
    ax.legend(
        title=text("sizeLegend", language), loc="lower left", bbox_to_anchor=(0.01, 0.05),
        labelspacing=1.4, borderpad=0.9, handletextpad=1.3, alignment="left"
    )

    # b: shares per country
    ax = fig.add_subplot(grid[1])
    rows = _shareRows(summary, topCountries, language)
    y = np.arange(len(rows))[::-1]
    for yi, (_, row) in zip(y, rows.iterrows()):
        ax.plot(
            [row["conventions_share"], row["links_share"]], [yi, yi],
            color="gray", linewidth=1.2, zorder=2
        )
    ax.scatter(
        rows["conventions_share"], y, s=30, color=RED, edgecolor="white", linewidth=0.6,
        zorder=3, label=text("conventionsShare", language)
    )
    ax.scatter(
        rows["links_share"], y, s=30, color=BLUE, edgecolor="white", linewidth=0.6,
        zorder=3, label=text("linksShare", language)
    )
    top = rows.iloc[0]
    for value, offset in ((top["conventions_share"], -1), (top["links_share"], 1)):
        ax.annotate(
            f"{value:.1f}%", (value, y[0]), xytext=(6 * offset, 0), textcoords="offset points",
            ha="left" if offset > 0 else "right", va="center", **numberText(fontsize=NOTE_SIZE + 0.5)
        )
    ax.set_xscale("log")
    ticks = [0.2, 0.5, 1, 2, 5, 10, 20, 50, 100]
    ax.set_xticks(ticks, [f"{t:g}" for t in ticks])
    ax.set_xticks([], minor=True)
    ax.set_xlim(0.15, 140)
    ax.set_yticks(y, rows["label"])
    ax.set_ylim(-0.7, len(rows) - 0.3)
    ax.set_xlabel(text("sharesAxis", language))
    ax.set_ylabel(text("country", language))
    ax.legend(loc="upper left", bbox_to_anchor=(0.005, 0.99))
    panelHeading(
        ax, "b",
        text("sharesTitle", language, n=len(conventions), m=int(summary["links"].sum())),
        x=-0.2, y=1.04
    )

    saveFigure(fig, dataPath, FILES.conventionGeography, formats, language)
    summary.to_csv(
        os.path.join(dataPath, FOLDER, FILES.countrySummary), index=False, encoding="utf-8-sig"
    )
    plt.show()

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

# Marker area in pt^2, proportional to the number of users
def _area(users) -> np.ndarray:
    return 2 + 0.04 * np.asarray(users, dtype=float)

# Convention name beside its circle, with a thin leader
def _labelPoint(
    ax: plt.Axes,
    row: pd.Series
) -> None:
    offsets = {
        "Midwest FurFest": (-42, 26), "Anthrocon": (52, 4), "Furry Weekend Atlanta": (-52, -26),
        "ConFuzzled": (-38, -30), "Eurofurence": (50, -4), "NordicFuzzCon": (46, 10)
    }
    dx, dy = offsets.get(row["name"], (20, 14))
    ax.annotate(
        row["name"], (row["x"], row["y"]), xytext=(dx, dy), textcoords="offset points",
        ha="center", va="center", fontsize=NOTE_SIZE, color=INK, zorder=5,
        bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor="none", alpha=0.85),
        arrowprops=dict(arrowstyle="-", color="black", linewidth=0.4, shrinkA=0, shrinkB=2)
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
    topCountries: int,
    language: LANGUAGE
) -> pd.DataFrame:
    top = summary.head(topCountries).copy()
    top["label"] = top["country"].map(lambda c: countryName(c, language))
    rest = summary.iloc[topCountries:]
    if len(rest):
        other = rest[["conventions", "links", "conventions_share", "links_share"]].sum()
        other["label"] = text("otherCountries", language, n=len(rest))
        top = pd.concat([top, other.to_frame().T], ignore_index=True)
    for column in ("conventions_share", "links_share"):
        top[column] = top[column].astype(float)

    return top
