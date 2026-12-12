from dataclasses import dataclass

# Output folder inside the data path
FOLDER = "Figure"

@dataclass(frozen=True)
class __FILES:
    conventionGeography: str = "fig1_convention_geography"         # + .pdf / .png
    communityCountry: str = "fig2_community_country"
    alignmentTests: str = "fig3_alignment_tests"
    countrySummary: str = "country_summary.csv"                     # Figure 1b, every country
    communityCountryInterest: str = "community_country_interest.csv" # Figure 2, every community x country
    alignmentSummary: str = "alignment_tests.csv"                   # Figure 3, one row per test
    mergeSplitTests: str = "fig4_merge_split"
    mergeSplitSummary: str = "merge_split_tests.csv"                # Figure 4, one row per run and statistic
    permutationTable: str = "table_permutation_tests"               # + .csv in <language>, tables.md
    stabilityTable: str = "table_seed_stability"
    mergeTable: str = "table_merge_split"
    tables: str = "tables.md"                                       # the three tables with titles and notes
FILES = __FILES()

# Saved to Data/Figure/<language>; pdf keeps the text editable
FORMATS = ("pdf", "png")
DPI = 300
WIDTH_IN = 7.2  # double-column width

# Sizes (points), in the proportions of the EVCS report: label 1, tick 0.9, note 0.8
LABEL_SIZE = 8
TICK_SIZE = 7
NOTE_SIZE = 6.5

# Fonts (as in the EVCS report): text in Arial, Chinese characters in SimSun (zh; Latin
# letters and digits stay in Arial), numbers written on the plot in Times New Roman
TEXT_FONT = {"en": ["Arial"], "zh": ["Arial", "SimSun"]}
NUMBER_FONT = "Times New Roman"

# Colours of the EVCS report (__plot.BAR_COLORS)
BAR_COLORS = (
    ("#2F7FC1", "#54B345", "#F3D266", "#D8383A"),
    ("#436C85", "#B73F42", "#DE9960", "#82B29B", "#EEE6CB"),
)
BLUE = BAR_COLORS[0][0]
RED = BAR_COLORS[0][3]
SLATE = BAR_COLORS[1][0]    # histogram and bar fill
INK = "#262626"             # seaborn whitegrid text
REFERENCE = "gray"          # dashed reference lines (mean, zero)
LAND = "whitesmoke"         # basemap fill, black borders
HEATMAP_CMAP = "RdBu_r"

# Country names as printed (the data uses short names)
COUNTRY_NAMES = {"USA": "United States", "UK": "United Kingdom"}
