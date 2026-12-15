import os
import numpy as np
import pandas as pd
import geopandas as gpd
from matplotlib.axes import Axes
from typing import Iterable

from __plot import plt, TICK_SIZE
from setting.mytype import PATHS
from analysis import loadNetwork
from .constant import FOLDER, FILES, FORMATS, FIG_SIZE, INK, BLUE, RED, LAND
from .__style import paperStyle, saveFigure, saveCaptions, numberText, countryName, legendBelow, letterSpace
from .__text import text

# Equal Earth, equal-area world projection
PROJECTION = "EPSG:8857"
# Space around the conventions in the cropped map, share of the longer side of their extent
MAP_MARGIN = 0.04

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

    1a (fig1a_convention_map), size "D_2_3": map of the conventions (convention locations, not
       user locations), cropped to them (MAP_MARGIN around); circle area grows with the square
       root of the number of users mentioning the convention (_area). The map fills the figure: the crop's shorter side is widened to
       the figure's shape.
    1b (fig1b_country_shares): per country, share of the conventions and share of the
       user-convention links (B), topCountries countries with the most links and the rest as one
       row; log scale, so equal distances are equal ratios. Size "D_1_3": 1a and 1b side by side
       are "W".

    basemap: polygon file of the countries (any format geopandas reads); default the Natural
        Earth low-resolution countries shipped with pyogrio.
    labelConventions: conventions named on the map.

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
    fig, ax = plt.figure("D_2_3")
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
    ax.grid(False)
    ax.set_axis_off()
    for n in (100, 1000, 5000):
        ax.scatter([], [], s=_area(n), color=BLUE, alpha=0.6, edgecolor="white", label=f"{n:,}")
    # Size key under the map, in one row
    ax.legend(
        title=text("sizeLegend"), loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=3,
        borderpad=0.8, handletextpad=0.8, columnspacing=2.5
    )
    # Crop to the conventions; the map fills the whole figure (after the legend and labels)
    fig.tight_layout()
    letterSpace(fig)  # before cropping, so the map fills the box left under the band
    _cropMap(ax, conventions["x"], conventions["y"], world.total_bounds)
    saveFigure(fig, dataPath, FILES.conventionMap, formats)

    # 1b: shares per country
    fig, ax = plt.figure("D_1_3")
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
    ticks = [0.2, 1, 5, 20, 100]  # few enough for a narrow figure (D_1_3)
    ax.set_xticks(ticks, [f"{t:g}" for t in ticks])
    ax.set_xticks([], minor=True)
    ax.set_xlim(0.15, 140)
    ax.set_yticks(y, rows["label"])
    ax.set_ylim(-0.7, len(rows) - 0.3)
    ax.set_xlabel(text("sharesAxis"))
    ax.set_ylabel(text("country"))
    # Under the plot, right-aligned with it: wider than the plot of a narrow figure (D_1_3)
    legendBelow(ax, align="right")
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
# Map limits: the points' extent plus MAP_MARGIN, its shorter side widened to the shape of the
# axes so the map fills the figure at an equal scale. The widening is centred on the points and
# moved to stay inside the world (bounds) as far as it can, so no empty band beyond the world.
# The axes' size comes from tight_layout, which in turn depends on the limits (labels), hence
# twice; plt.plot lays it out again when saving, with the same result.
def _cropMap(
    ax: Axes,
    x: Iterable[float],
    y: Iterable[float],
    bounds: Iterable[float],
    margin: float = MAP_MARGIN
) -> None:
    x = np.asarray(list(x), dtype=float)
    y = np.asarray(list(y), dtype=float)
    x0, x1, y0, y1 = np.min(x), np.max(x), np.min(y), np.max(y)
    pad = margin * max(x1 - x0, y1 - y0)
    x0, x1, y0, y1 = x0 - pad, x1 + pad, y0 - pad, y1 + pad
    bx0, by0, bx1, by1 = bounds
    fig = ax.figure
    ax.set_aspect("equal", adjustable="box")
    for _ in range(2):
        fig.tight_layout() # type: ignore
        box = ax.get_position(original=True)
        shape = (box.height * fig.get_figheight()) / (box.width * fig.get_figwidth()) # type: ignore
        if (y1 - y0) / (x1 - x0) < shape:
            ax.set_xlim(x0, x1)
            ax.set_ylim(*_widen(y0, y1, shape * (x1 - x0), by0, by1))
        else:
            ax.set_ylim(y0, y1)
            ax.set_xlim(*_widen(x0, x1, (y1 - y0) / shape, bx0, bx1))

# [lo, hi] widened to size: centred on it, then moved inside [boundLo, boundHi] as far as it
# can without leaving out any of [lo, hi]
def _widen(
    lo: float,
    hi: float,
    size: float,
    boundLo: float,
    boundHi: float
) -> tuple[float, float]:
    if size >= boundHi - boundLo:
        centre = (boundLo + boundHi) / 2
    else:
        centre = min(max((lo + hi) / 2, boundLo + size / 2), boundHi - size / 2)
    centre = min(max(centre, hi - size / 2), lo + size / 2)

    return centre - size / 2, centre + size / 2

# Circle area (pt^2): grows with the square root of the users, so that conventions with few
# users stay visible next to the largest (1 user ~ 7.5 pt across, 100 ~ 15 pt, 7,000 ~ 40 pt)
def _area(users) -> np.ndarray:
    return 30 + 15 * np.sqrt(np.asarray(users, dtype=float))

# Convention name beside its circle, with a thin leader (offsets in points)
def _labelPoint(
    ax: Axes,
    row: pd.Series
) -> None:
    offsets = {
        "Midwest FurFest": (-110, 70), "Anthrocon": (130, 10), "Furry Weekend Atlanta": (140, -85),
        "ConFuzzled": (-110, 55), "Eurofurence": (125, -10), "NordicFuzzCon": (115, 30)
    }
    # Long names on two lines, to fit between the coasts
    lines = {"Furry Weekend Atlanta": "Furry Weekend\nAtlanta"}
    dx, dy = offsets.get(row["name"], (50, 35))
    ax.annotate(
        lines.get(row["name"], row["name"]), (row["x"], row["y"]), xytext=(dx, dy), textcoords="offset points", # type: ignore
        ha="center", va="center", fontsize=TICK_SIZE, color=INK, zorder=5,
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
