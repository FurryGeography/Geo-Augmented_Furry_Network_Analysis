"""Look of the paper figures (after the plotting style of the Global EVCS Annual Report) and saving."""
import os
import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgba
from typing import Iterable

from setting.mytype import PATHS
from .constant import (
    FOLDER, DPI, LABEL_SIZE, TICK_SIZE, NOTE_SIZE, TEXT_FONT, NUMBER_FONT, INK, COUNTRY_NAMES
)
from .__text import LANGUAGE, _COUNTRY_ZH

def paperStyle(language: LANGUAGE = "en") -> None:
    """seaborn whitegrid, Arial (+ SimSun for Chinese) with bold axis labels, framed white legends."""
    fonts = TEXT_FONT[language]
    # Formulas ($...$) in Arial; mathtext has no font fallback, see mathFont
    font = fonts[0]
    plt.style.use("seaborn-v0_8-whitegrid")
    mpl.rcParams.update({
        # An explicit list (not "sans-serif"), so a glyph missing from Arial is taken from SimSun
        "font.family": fonts + ["DejaVu Sans"],
        "font.size": TICK_SIZE,
        "xtick.labelsize": TICK_SIZE,
        "ytick.labelsize": TICK_SIZE,
        "axes.labelsize": LABEL_SIZE,
        # SimSun has no bold face: bold Latin beside regular Chinese reads as a mistake
        "axes.labelweight": "bold" if language == "en" else "normal",
        "axes.titlesize": LABEL_SIZE,
        "axes.unicode_minus": True,
        "axes.formatter.use_mathtext": False,
        "axes.linewidth": 0.6,
        "grid.linewidth": 0.5,
        "legend.fontsize": NOTE_SIZE,
        "legend.title_fontsize": NOTE_SIZE,
        "legend.facecolor": "white",
        "legend.edgecolor": "lightgray",
        "legend.frameon": True,
        "legend.framealpha": 1.0,
        "mathtext.fontset": "custom",
        "mathtext.rm": font,
        "mathtext.it": f"{font}:italic",
        "mathtext.bf": f"{font}:bold",
        "mathtext.default": "rm",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.dpi": DPI
    })

def saveFigure(
    fig: plt.Figure,
    dataPath: PATHS,
    name: str,
    formats: Iterable[str],
    language: LANGUAGE
) -> list[str]:
    """Data/Figure/<language>/<name>.<format> for every format; returns the paths."""
    saveDir = os.path.join(dataPath, FOLDER, language)
    os.makedirs(saveDir, exist_ok=True)
    paths = []
    for fmt in formats:
        path = os.path.join(saveDir, f"{name}.{fmt}")
        fig.savefig(path, bbox_inches="tight", pad_inches=0.03, facecolor="white")
        paths.append(path)

    return paths

def panelHeading(
    ax: plt.Axes,
    letter: str,
    title: str = "",
    x: float = 0.0,
    y: float = 1.03
) -> None:
    """Bold panel letter and the panel title on one baseline, above the axes (axes fraction)."""
    ax.annotate(
        letter, (x, y), xycoords="axes fraction", fontsize=LABEL_SIZE + 2, fontweight="bold",
        ha="left", va="baseline", color=INK, annotation_clip=False
    )
    if title:
        ax.annotate(
            title, (x, y), xycoords="axes fraction", xytext=(12, 0), textcoords="offset points",
            fontsize=LABEL_SIZE, ha="left", va="baseline", color=INK, annotation_clip=False
        )

def numberText(**kwargs) -> dict:
    """Text keywords for numbers written on a plot (Times New Roman)."""
    return {"fontfamily": NUMBER_FONT, "color": INK, **kwargs}

def mathFont(
    value: str,
    language: LANGUAGE
) -> dict:
    """
    Text keywords for a string: mathtext sets the text around a formula ($...$) in the string's
    first font, with no fallback, so a Chinese string with a formula is set in SimSun (the
    formula itself stays in Arial; Latin words can be put in $\\mathrm{...}$).
    """
    chinese = any("\u4e00" <= c <= "\u9fff" or "\u3000" <= c <= "\u303f" or "\uff00" <= c <= "\uffef" for c in value)
    return {"fontfamily": TEXT_FONT[language][-1]} if language == "zh" and "$" in value and chinese else {}

def transparent(
    color: str,
    alpha: float
) -> tuple:
    return to_rgba(color, alpha)

def countryName(
    country: str,
    language: LANGUAGE = "en"
) -> str:
    if language == "zh":
        return _COUNTRY_ZH.get(country, country)
    return COUNTRY_NAMES.get(country, country)

def signed(
    value: float,
    digits: int,
    language: LANGUAGE = "en"
) -> str:
    """+0.0012 / −0.0012 with a true minus sign."""
    return f"{value:+.{digits}f}".replace("-", "−")
