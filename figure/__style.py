"""
Look of the paper figures and saving, with the plotting helpers of the Flooding paper
(Code/__plot, copied from Flooding paper/DataProcess/_plot; figure sizes of this paper):
plotSet, plt.figure(figsize) -> (fig, ax), plt.plot(path, saveName, fig) = fig.tight_layout(),
save, close. One figure per file (3b: two panels with plt.subplot); size "D" (13 x 12 in) by
default; a blank band at the top of every figure for the panel letter added in PowerPoint.
"""
import os, re, warnings
import matplotlib as mpl
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from matplotlib.axes import Axes
from matplotlib.legend import Legend
from matplotlib.transforms import ScaledTranslation
from matplotlib.offsetbox import AnchoredOffsetbox, DrawingArea
from typing import Iterable

from __plot import plt, plotSet, NOTE_SIZE
from __plot.__setting import FIG_SIZE
from setting.mytype import PATHS
from .constant import FOLDER, FILES, TEXT_FONT, INK, COUNTRY_NAMES, LETTER_SIZE, SLIDE_WIDTH

def paperStyle() -> None:
    """
    plotSet() of __plot (seaborn whitegrid, label 28 / tick 25 pt, bold axis labels, framed white
    legends, 300 dpi), with the text in TEXT_FONT (Arial) instead of its Sans Serif Collection;
    formulas ($...$) in Arial too, fonts embedded as TrueType if a pdf is saved (editable text).
    """
    plotSet()
    mpl.rcParams.update({
        "font.family": [TEXT_FONT, "DejaVu Sans"],
        "mathtext.fontset": "custom",
        "mathtext.rm": TEXT_FONT,
        "mathtext.it": f"{TEXT_FONT}:italic",
        "mathtext.bf": f"{TEXT_FONT}:bold",
        "mathtext.default": "rm",
        "pdf.fonttype": 42,
        "ps.fonttype": 42
    })

def saveFigure(
    fig: Figure,
    dataPath: PATHS,
    name: str,
    formats: Iterable[str],
    fitLegend: bool = False,
    letterRows: bool = False
) -> list[str]:
    """
    Data/Figure/<name>.<format> for every format with __plot.plt.plot, which lays the figure out
    with fig.tight_layout(), saves it and closes it. The image is the whole figure at exactly its
    FIG_SIZE (e.g. "D" 13 x 12 in = 3900 x 3600 px), so figures whose sizes add up
    (D_2_3 + D_1_3 = W) line up side by side. Keeps a blank band at the top for the panel letter
    (letterSpace; letterRows: above every row of panels, for panels stacked a, b, c). fitLegend: the figure has a figure legend at the bottom (loc "lower center")
    and no legend row; the subplots are raised above it with plt.plot's bottom= (legendSpace).
    Warns if anything lies outside the figure.
    """
    fig.tight_layout()
    letterSpace(fig, everyRow=letterRows)
    fig.tight_layout()
    bottom = legendSpace(fig) if fitLegend else None
    if bottom is not None:
        fig.subplots_adjust(bottom=bottom)
    checkFit(fig, name)
    saveDir = os.path.join(dataPath, FOLDER)
    os.makedirs(saveDir, exist_ok=True)
    formats = list(formats)
    for fmt in formats[:-1]:
        fig.savefig(os.path.join(saveDir, f"{name}.{fmt}"), facecolor="white")
    plt.plot(saveDir, f"{name}.{formats[-1]}", fig, bottom=bottom, facecolor="white")

    return [os.path.join(saveDir, f"{name}.{fmt}") for fmt in formats]

def legendSpace(
    fig: Figure,
    gap: float = 0.25
) -> float:
    """
    Bottom of the subplots (figure fraction) that puts the figure legend (loc "lower center",
    the last one) gap inches below the tick labels and axis labels of the bottom row. For
    plt.plot(bottom=...); call after a tight_layout. A legend row in the GridSpec instead would
    make every gap between rows as tall as the one above the legend.
    """
    renderer = fig.canvas.get_renderer()
    height = fig.bbox.height
    top = fig.legends[-1].get_window_extent(renderer).y1 / height
    depth = 0.0
    for ax in fig.axes:
        spec = ax.get_subplotspec()
        if spec is not None and spec.rowspan.stop == spec.get_gridspec().nrows:
            depth = max(depth, ax.get_position().y0 - ax.get_tightbbox(renderer).y0 / height)

    return top + gap / fig.get_figheight() + depth

def letterSpace(
    fig: Figure,
    size: float = LETTER_SIZE,
    slideWidth: float = SLIDE_WIDTH,
    everyRow: bool = False
) -> float:
    """
    Blank band at the top of the figure for a panel letter of size pt added in PowerPoint, on a
    slide slideWidth cm wide that holds a "W" figure: one line of the letter (1.2 x size) at the
    slide's scale, in pt of the figure. tight_layout leaves its pad (1.08 x font size) above the
    highest element; an invisible spacer above every top-row axes (above its title, legend and
    labels) makes up the rest, so plt.plot's tight_layout keeps the band. Call after a
    tight_layout; axes that have their spacer already are left alone. everyRow: a spacer above
    every axes, so the gaps between rows hold the band too (panels stacked, a letter above each
    row). Returns the band (pt of the figure).
    """
    scale = slideWidth / 2.54 / FIG_SIZE.W[0]
    band = 1.2 * size / scale
    extra = band - 1.08 * mpl.rcParams["font.size"]
    if extra <= 0:
        return band
    renderer = fig.canvas.get_renderer()
    for ax in fig.axes:
        spec = ax.get_subplotspec()
        if spec is None or (spec.rowspan.start != 0 and not everyRow) or any(a.get_gid() == "letterSpace" for a in ax.artists):
            continue
        above = max(0.0, (ax.get_tightbbox(renderer).y1 - ax.get_window_extent(renderer).y1) * 72 / fig.dpi)
        spacer = AnchoredOffsetbox(
            "lower left", child=DrawingArea(1, extra), pad=0, borderpad=0, frameon=False,
            bbox_to_anchor=(0, 1), bbox_transform=ax.transAxes + ScaledTranslation(0, above / 72, fig.dpi_scale_trans)
        )
        spacer.set_gid("letterSpace")
        ax.add_artist(spacer)
        spacer.set_clip_on(False)

    return band

def checkFit(
    fig: Figure,
    name: str = "figure"
) -> None:
    """
    Warns when part of the figure (labels, legend, annotations) lies outside the figure: saved at
    its exact size, that part would be cut off. tight_layout fits the axes with their labels,
    legends and texts, but not text placed in figure coordinates (fig.text, fig.legend).
    """
    fig.draw_without_rendering()
    content = fig.get_tightbbox()   # inches
    width, height = fig.get_size_inches()
    tol = 1 / fig.dpi
    if (content.x0 < -tol or content.y0 < -tol
            or content.x1 > width + tol or content.y1 > height + tol):
        warnings.warn(
            f"{name}: content spans x {content.x0:.2f} to {content.x1:.2f}, y {content.y0:.2f} to "
            f"{content.y1:.2f} in, outside the {width:g} x {height:g} in figure; that part is cut off",
            stacklevel=3
        )

def legendBelow(
    ax: Axes,
    align: str = "center",
    gap: float = 0,
    **kwargs
) -> Legend:
    """
    Legend under the plot, below the x tick labels and the x label. An axes legend a fixed distance
    under the axes: it moves with the axes, so tight_layout keeps room for it.
    align: "left", "center" or "right", the edge of the plot it lines up with.
    gap: extra points between the x label and the legend (the legend's own pad comes on top).
    """
    fig = ax.figure
    fig.draw_without_rendering()
    depth = (ax.bbox.y0 - ax.xaxis.get_tightbbox().y0) * 72 / fig.dpi   # points under the axes
    below = ax.transAxes + ScaledTranslation(0, -(depth + gap) / 72, fig.dpi_scale_trans)
    x = {"left": 0.0, "center": 0.5, "right": 1.0}[align]

    return ax.legend(loc=f"upper {align}", bbox_to_anchor=(x, 0), bbox_transform=below, **kwargs)

def saveCaptions(
    dataPath: PATHS,
    captions: dict[str, tuple[str, str]]
) -> None:
    """
    Title and notes of every figure (the text that is not drawn): Data/Figure/figures.md, one
    section per figure file; the sections of the given figures are replaced, others kept.
    captions: file name -> (title, notes).
    """
    path = os.path.join(dataPath, FOLDER, FILES.captions)
    sections = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for part in re.split(r"^## ", f.read(), flags=re.M)[1:]:
                name, _, body = part.partition("\n")
                sections[name.strip()] = body.strip()
    for name, (title, notes) in captions.items():
        sections[name] = f"**{title}**\n\n{notes}".strip()
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(f"## {name}\n\n{sections[name]}" for name in sorted(sections)) + "\n")

def numberText(**kwargs) -> dict:
    """Text keywords for numbers written on a plot (note size, the text font)."""
    return {"color": INK, "fontsize": NOTE_SIZE, **kwargs}

def transparent(
    color: str,
    alpha: float
) -> tuple:
    return to_rgba(color, alpha)

def countryName(country: str) -> str:
    """Country name as printed (the data uses short names)."""
    return COUNTRY_NAMES.get(country, country)

def signed(
    value: float,
    digits: int
) -> str:
    """+0.0012 / −0.0012 with a true minus sign."""
    return f"{value:+.{digits}f}".replace("-", "−")
