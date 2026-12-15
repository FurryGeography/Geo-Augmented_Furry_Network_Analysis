import matplotlib.pyplot as plt
from dataclasses import dataclass
from typing import TypedDict

# Fig size
LABEL_SIZE = 28
TICK_SIZE = int(LABEL_SIZE * 0.9)
NOTE_SIZE = int(LABEL_SIZE * 0.7)
@dataclass(frozen=True)
class __FIG_SIZE:
    D: tuple[int, int] = (13, 12)   # Default
    W: tuple[int, int] = (26, 12)   # Wide
    D_2_3: tuple[float, int] = (17.33, 12)  # Default 2/3
    D_1_3: tuple[float, int] = (8.67, 12)   # Default 1/3
    D_1_4: tuple[float, int] = (6.5, 12)    # Default 1/4
    D_3_4: tuple[float, int] = (19.5, 12)   # Default 3/4
    SINGLE: tuple[int, int] = (17, 17)   # Single
    # Special
    ...
FIG_SIZE = __FIG_SIZE()

# Boxplot color kwgs
class __BoxplotKwargs(TypedDict):
    medianprops: dict[str, str]
    whiskerprops: dict[str, str]
    capprops: dict[str, str]
    meanprops: dict[str, str]

BOX_KWARGS: __BoxplotKwargs = {
    "medianprops": {"color": "white"},
    "whiskerprops": {"color": "gray"},
    "capprops": {"color": "gray"},
    "meanprops": {"markerfacecolor": "lightgreen"},
}