from dataclasses import dataclass

# Output folder inside the data path
FOLDER = "Network"

@dataclass(frozen=True)
class __FILES:
    mentions: str = "convention_mention_posts.parquet"  # one row per (post, convention)
    users: str = "users_vstar.parquet"                  # V*, uid = row/column index of F and B
    follows: str = "follows_vstar.parquet"              # F: src_uid -> dst_uid
    userConvention: str = "user_convention.parquet"     # B: uid, conv_idx
    conventions: str = "conventions_vstar.csv"          # conv_idx, coordinates
    excluded: str = "excluded_users.csv"                # users removed from V*, with the reason
    summary: str = "summary.md"                         # counts at every filtering step
    checkFolder: str = "check"                          # files for checking mentions by hand
    aliasStats: str = "alias_stats.csv"
    samples: str = "mention_samples.csv"
    annotation: str = "mention_annotation.xlsx"         # stratified sample of pairs to label by hand
    annotationKey: str = "mention_annotation_key.csv"   # stratum of every sample_id (kept from the labeller)
    precision: str = "mention_precision.csv"            # precision of B, B_strict, abbreviation-only pairs
FILES = __FILES()

# DuckDB
MEMORY_LIMIT = "12GB"
THREADS = 16

# Moderation labels that remove an account from V*
BAD_LABELS = ("bot", "spam", "impersonation", "!hide", "!takedown")

# Text searched for mentions: post text without accents + every hashtag as "#tag" (alt text is not used)
TEXT_SQL = (
    "strip_accents(coalesce(text, '')) || ' ' || "
    "coalesce(array_to_string(list_transform(tags, lambda x: '#' || x), ' '), '')"
)

# sfw_only aliases (bare abbreviations such as MFF) are ignored in posts containing any of these
# words; "mff" itself is deliberately not in the list
EXPLICIT_WORDS = (
    r"\b(?:nsfw|porn\w*|sex\w*|fuck\w*|cock\w*|dick\w*|puss(?:y|ies)|cum\w*|threesome|3some|"
    r"ffm|mmf|mfm|fmf|nude\w*|naked|horny|blowjob\w*|anal|tits|boobs|onlyfans|xxx|creampie|"
    r"orgy|gangbang|bbc|milf|slut\w*|kink\w*|fetish\w*|bdsm)\b"
)

# Hand check of the matching (annotate_mentions): pairs per stratum, posts shown per pair, seed
ANNOTATION_PER_STRATUM = 40
ANNOTATION_POSTS = 3
ANNOTATION_SEED = 2026
# Abbreviations with a stratum of their own (the other bare abbreviations share one)
ANNOTATION_ABBREVIATIONS = {
    "MFF": "midwest_furfest",
    "FWA": "furry_weekend_atlanta",
    "ANE": "anthro_new_england",
    "TFF": "texas_furry_fiesta"
}
# B_strict pairs by the convention's V* users: high >= 500, middle 50-499, low < 50
ANNOTATION_FREQUENCY = (500, 50)
