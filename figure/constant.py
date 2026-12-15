from dataclasses import dataclass
from __plot import BAR_COLORS   # colours of the EVCS report

# Output folder inside the data path
FOLDER = "Figure"

@dataclass(frozen=True)
class __FILES:
    # One figure per file (+ .png), size "D" of __plot unless said otherwise
    conventionMap: str = "fig1a_convention_map"
    countryShares: str = "fig1b_country_shares"
    communityCountry: str = "fig2_community_country"
    observedAMI: str = "fig3a_observed_ami"
    testsAll: str = "fig3b_tests_all_users"
    testsNoUSA: str = "fig3c_tests_no_usa"
    mergeRatio: str = "fig4a_merged_to_split"
    mergeSame: str = "fig4b_same_following"
    captions: str = "figures.md"                                    # title and notes of every figure
    countrySummary: str = "country_summary.csv"                     # Figure 1b, every country
    communityCountryInterest: str = "community_country_interest.csv" # Figure 2, every community x country
    alignmentSummary: str = "alignment_tests.csv"                   # Figure 3, one row per test
    mergeSplitSummary: str = "merge_split_tests.csv"                # Figure 4, one row per run and statistic
    permutationTable: str = "table_permutation_tests"               # + .csv, tables.md
    stabilityTable: str = "table_seed_stability"
    mergeTable: str = "table_merge_split"
    alphaTable: str = "table_alpha_sensitivity"
    alphaTestTable: str = "table_alpha_tests"
    tables: str = "tables.md"                                       # the tables with titles and notes
FILES = __FILES()

# Saved to Data/Figure, png only (pass formats=("png", "pdf") for an editable pdf)
FORMATS = ("png",)
# Figure size of __plot (FIG_SIZE: D 13 x 12 in, W 26 x 12 in, ...)
FIG_SIZE = "D"

# Fonts (as in the EVCS report): text in Arial, numbers written on the plot in Times New Roman
TEXT_FONT = "Arial"
NUMBER_FONT = "Times New Roman"

BLUE = BAR_COLORS[0][0]
RED = BAR_COLORS[0][3]
SLATE = BAR_COLORS[1][0]    # histogram and bar fill
INK = "#262626"             # seaborn whitegrid text
REFERENCE = "gray"          # dashed reference lines (mean, zero)
LAND = "whitesmoke"         # basemap fill, black borders
HEATMAP_CMAP = "RdBu_r"

# Country names as printed (the data uses short names)
COUNTRY_NAMES = {"USA": "United States", "UK": "United Kingdom"}
