"""
Look of the paper figures and saving, with the plotting helpers of the Global EVCS Annual Report
(Code/__plot: plotSet, setLanguage, figure, plot, FIG_SIZE, LABEL_SIZE / TICK_SIZE / NOTE_SIZE).
One figure per file, no subplots; size "D" (13 x 12 in) by default.
"""
import os, re
import matplotlib as mpl
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from matplotlib.axes import Axes
from typing import Iterable

from __plot import plt, plotSet, NOTE_SIZE
from setting.mytype import PATHS
from .constant import FOLDER, FILES, FIG_SIZE, TEXT_FONT, NUMBER_FONT, INK, COUNTRY_NAMES

def paperStyle() -> None:
    """
    plotSet() and setLanguage("en") of __plot (seaborn whitegrid, Arial, label 28 / tick 25 pt,
    bold axis labels, framed white legends, 300 dpi); formulas ($...$) in Arial too, fonts
    embedded as TrueType if a pdf is saved (editable text).
    """
    plotSet()
    plt.setLanguage("en")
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

def newFigure(figsize: str | tuple[float, float] = FIG_SIZE) -> tuple[Figure, Axes]:
    """One figure with one axes (__plot.plt.figure, constrained layout)."""
    return plt.figure(figsize)

def saveFigure(
    fig: Figure,
    dataPath: PATHS,
    name: str,
    formats: Iterable[str]
) -> list[str]:
    """Data/Figure/<name>.<format> for every format, then closes the figure (__plot.plt.plot)."""
    saveDir = os.path.join(dataPath, FOLDER)
    os.makedirs(saveDir, exist_ok=True)
    formats = list(formats)
    for fmt in formats[:-1]:
        fig.savefig(os.path.join(saveDir, f"{name}.{fmt}"), bbox_inches="tight", facecolor="white")
    plt.plot(saveDir, f"{name}.{formats[-1]}", fig, bbox_inches="tight", facecolor="white")

    return [os.path.join(saveDir, f"{name}.{fmt}") for fmt in formats]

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
    """Text keywords for numbers written on a plot (Times New Roman, note size)."""
    return {"fontfamily": NUMBER_FONT, "color": INK, "fontsize": NOTE_SIZE, **kwargs}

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
