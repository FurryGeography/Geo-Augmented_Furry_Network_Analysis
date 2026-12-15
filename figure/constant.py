from dataclasses import dataclass
from __plot import BAR_COLORS   # colours of the Flooding paper / EVCS report

# Output folder inside the data path
FOLDER = "Figure"

@dataclass(frozen=True)
class __FILES:
    # One figure per file (+ .png), size "D" of __plot unless said otherwise
    conventionMap: str = "fig1a_convention_map"
    countryShares: str = "fig1b_country_shares"
    communityCountry: str = "fig2_community_country"
    observedAMI: str = "fig3a_observed_ami"
    tests: str = "fig3b_permutation_tests"
    merge: str = "fig4_merge_split"
    weightSensitivity: str = "fig5_weight_sensitivity"
    captions: str = "figures.md"                                    # title and notes of every figure
    countrySummary: str = "country_summary.csv"                     # Figure 1b, every country
    communityCountryInterest: str = "community_country_interest.csv" # Figure 2, every community x country
    alignmentSummary: str = "alignment_tests.csv"                   # Figure 3, one row per test
    mergeSplitSummary: str = "merge_split_tests.csv"                # Figure 4, one row per run and statistic
    weightSensitivitySummary: str = "weight_sensitivity.csv"        # Figure 5, one row per sample, panel, layer and α
    permutationTable: str = "table_permutation_tests"               # + .csv, tables.md
    stabilityTable: str = "table_seed_stability"
    mergeTable: str = "table_merge_split"
    alphaTable: str = "table_alpha_sensitivity"
    alphaTestTable: str = "table_alpha_tests"
    tables: str = "tables.md"                                       # the tables with titles and notes
FILES = __FILES()

# Saved to Data/Figure, png only (pass formats=("png", "pdf") for an editable pdf)
FORMATS = ("png",)
# Figure size, a name of FIG_SIZE in __plot/__setting.py (D 13 x 12 in, W 26 x 12 in,
# D_2_3 17.33 x 12 in, D_1_3 8.67 x 12 in)
FIG_SIZE = "D"

# Font of every text, numbers written on the plots too (one font, so all notes read as NOTE_SIZE)
TEXT_FONT = "Arial"
# Panel letters (a, b, c) are added in PowerPoint at LETTER_SIZE pt, on a slide SLIDE_WIDTH cm wide
# that holds a "W" figure (26 in: 1a + 1b, 3a + 3b): every figure keeps a blank band at its top,
# one line of that letter at the slide's scale
LETTER_SIZE = 12
SLIDE_WIDTH = 19.05

BLUE = "#2F7FC1"            # first palette of the EVCS report (not in BAR_COLORS of __plot)
RED = "#D8383A"
ORANGE = BAR_COLORS[0][2]   # third line colour (Figure 5), checked against RED and BLUE for colour blindness
SLATE = BAR_COLORS[0][0]    # histogram and bar fill
INK = "#262626"             # seaborn whitegrid text
REFERENCE = "gray"          # dashed reference lines (mean, zero)
LAND = "whitesmoke"         # basemap fill, black borders
HEATMAP_CMAP = "RdBu_r"

# Country names as printed (the data uses short names)
COUNTRY_NAMES = {"USA": "United States", "UK": "United Kingdom"}
