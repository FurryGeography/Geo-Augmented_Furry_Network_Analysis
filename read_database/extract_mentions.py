import os, re
import pandas as pd
from tqdm import tqdm
from typing import cast

from setting.mytype import PATHS
from Fur_con.constant import FOLDER as CON_FOLDER, FILES as CON_FILES
from .constant import FOLDER, FILES, TEXT_SQL, EXPLICIT_WORDS
from .connect import connectDatabase

def extractMentions(
    dbPath: PATHS,
    dataPath: PATHS,
    checkFiles: bool = False,
    showProgress: bool = True
) -> pd.DataFrame:
    """
    Convention mentions in posts: one row per (post, convention), saved to
    Data/Network/convention_mention_posts.parquet. Needs Data/Fur_con/convention_aliases.csv.

    Pass 1 (DuckDB / RE2) keeps the posts matching any alias and returns every non-overlapping
    match, leftmost-first over the alias priority order. Pass 2 maps each matched string back to
    its alias: the first alias (in priority order) matching the whole string is the one RE2 used.

    checkFiles=True also saves Data/Network/check/alias_stats.csv (posts and users per alias)
    and mention_samples.csv (8 random posts per convention) for checking matches by hand.
    """
    saveDir = os.path.join(dataPath, FOLDER)
    os.makedirs(saveDir, exist_ok=True)

    aliases = pd.read_csv(
        os.path.join(dataPath, CON_FOLDER, CON_FILES.aliases),
        encoding="utf-8-sig",
        keep_default_na=False
    ).sort_values("alias_id") # File order = priority order
    bigPattern = "(?i)" + "|".join(f"(?:{p})" for p in aliases["pattern"])

    # Pass 1: candidate posts and their matched strings
    with tqdm(total=2, desc="Mentions | scan posts", disable=not showProgress) as bar:
        con = connectDatabase(dbPath)
        candidates = con.execute(
            f"""
            SELECT uri, author_did, created_at, is_reply, is_quote, txt,
                   regexp_extract_all(txt, ?) AS hits
            FROM (
                SELECT uri, author_did, created_at,
                       reply_parent_uri IS NOT NULL AS is_reply,
                       quote_uri IS NOT NULL AS is_quote,
                       {TEXT_SQL} AS txt
                FROM posts
            )
            WHERE regexp_matches(txt, ?)
            """,
            [bigPattern, bigPattern]
        ).df()
        con.close()
        bar.update(1)

        # Pass 2: matched string -> alias
        bar.set_description("Mentions | map matches")
        compiled = [
            (a, re.compile(a["pattern"], re.I | re.A)) # re.ASCII keeps \b and \s like RE2's
            for a in aliases.to_dict("records")
        ]
        aliasOf = {}
        def findAlias(s: str):
            if s not in aliasOf:
                aliasOf[s] = next((a for a, rx in compiled if rx.fullmatch(s)), None)
            return aliasOf[s]

        explicitRe = re.compile(EXPLICIT_WORDS, re.I | re.A)
        rows, nDropped = [], 0
        for post in candidates.itertuples(index=False):
            seen = set()
            explicit = None # Computed only when needed
            for s in cast(list[str], post.hits):
                alias = findAlias(s)
                if alias is None:
                    continue
                # Bare abbreviations do not count in explicit posts
                if alias["sfw_only"] == 1:
                    if explicit is None:
                        explicit = bool(explicitRe.search(cast(str, post.txt)))
                    if explicit:
                        nDropped += 1
                        continue
                # One row per post and convention
                if alias["convention_id"] in seen:
                    continue
                seen.add(alias["convention_id"])
                rows.append((
                    post.uri, post.author_did, post.created_at, post.is_reply, post.is_quote,
                    alias["convention_id"], alias["alias_id"], s
                ))
        bar.update(1)
        bar.set_description("Mentions")

    mentions = pd.DataFrame(
        rows,
        columns=["uri", "author_did", "created_at", "is_reply", "is_quote",
                 "convention_id", "alias_id", "matched_text"]
    )
    mentions["created_at"] = pd.to_datetime(mentions["created_at"], utc=True) # DuckDB returns local time
    mentions.to_parquet(os.path.join(saveDir, FILES.mentions), index=False)

    if showProgress:
        print(
            f"{len(candidates):,} candidate posts -> {len(mentions):,} post-convention mentions "
            f"by {mentions['author_did'].nunique():,} users, {mentions['convention_id'].nunique()} conventions; "
            f"{nDropped:,} bare-abbreviation matches dropped from explicit posts"
        )

    if checkFiles:
        _saveCheckFiles(mentions, aliases, candidates, os.path.join(saveDir, FILES.checkFolder))

    return mentions

# Posts / users per alias, and random example posts per convention
def _saveCheckFiles(
    mentions: pd.DataFrame,
    aliases: pd.DataFrame,
    candidates: pd.DataFrame,
    checkDir: str
) -> None:
    os.makedirs(checkDir, exist_ok=True)

    grouped = mentions.groupby("alias_id")
    stats = aliases.merge(
        pd.DataFrame({
            "n_posts": grouped.size(),
            "n_users": grouped["author_did"].nunique(),
            "examples": grouped["matched_text"].agg(
                lambda s: " | ".join(s.str.lower().value_counts().index[:8])
            )
        }).reset_index(),
        on="alias_id",
        how="left"
    ).fillna({"n_posts": 0, "n_users": 0, "examples": ""})
    stats.sort_values("n_users", ascending=False).to_csv(
        os.path.join(checkDir, FILES.aliasStats), index=False, encoding="utf-8-sig"
    )

    text = dict(zip(candidates["uri"], candidates["txt"]))
    samples = mentions.sample(frac=1, random_state=42).groupby("convention_id").head(8)
    contexts = []
    for r in samples.itertuples():
        body = text[r.uri]
        p = body.lower().find(cast(str, r.matched_text).lower())
        contexts.append(body[max(0, p - 120): p + 160].replace("\n", " "))
    samples.assign(context=contexts)[
        ["convention_id", "matched_text", "uri", "created_at", "context"]
    ].sort_values("convention_id").to_csv(
        os.path.join(checkDir, FILES.samples), index=False, encoding="utf-8-sig"
    )

    return
