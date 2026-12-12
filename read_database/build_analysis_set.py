import os, re
import pandas as pd
from tqdm import tqdm
from typing import Iterable

from setting.mytype import PATHS
from Fur_con.constant import FOLDER as CON_FOLDER, FILES as CON_FILES
from .constant import FOLDER, FILES, BAD_LABELS
from .connect import connectDatabase, getPostsWindow

def buildAnalysisSet(
    dbPath: PATHS,
    dataPath: PATHS,
    badLabels: Iterable[str] = BAD_LABELS,
    excludeConventionAccounts: bool = True,
    showProgress: bool = True
) -> pd.DataFrame:
    """
    Analysis users V*, following network F on V* and user-convention matrix B, saved to Data/Network.
    Needs Data/Fur_con (conventions, aliases) and Data/Network/convention_mention_posts.parquet.

    V* = core accounts whose follow list was crawled completely (crawl_state follows = done)
         AND that mention at least one usable convention in the posts window
         - accounts carrying a moderation label in badLabels
         - conventions' own accounts (handle matches a convention, e.g. anthrocon.org)
    A usable convention has coordinates, is not online-only and has no exclude_reason.
    Every V* user's complete follow list was crawled, so F_ij = 0 inside V* means
    "i does not follow j" (confirmed absence), not "unknown".

    Outputs: users_vstar.parquet, follows_vstar.parquet, user_convention.parquet (B; n_posts_strict
    leaves out bare abbreviations, so B_strict = rows with n_posts_strict > 0), conventions_vstar.csv,
    excluded_users.csv, summary.md. Returns the counts at every filtering step.
    """
    saveDir = os.path.join(dataPath, FOLDER)
    conDir = os.path.join(dataPath, CON_FOLDER)
    os.makedirs(saveDir, exist_ok=True)

    con = connectDatabase(dbPath)
    steps = []
    def step(name: str, sqlOrN) -> int:
        n = sqlOrN if isinstance(sqlOrN, int) else con.sql(sqlOrN).fetchall()[0][0]
        steps.append((name, int(n)))
        return int(n)

    with tqdm(total=6, desc="Analysis set | users", disable=not showProgress) as bar:
        # Conventions and mentions
        conventions = pd.read_csv(
            os.path.join(conDir, CON_FILES.conventions),
            encoding="utf-8-sig",
            dtype={"exclude_reason": str}
        )
        conventions["exclude_reason"] = conventions["exclude_reason"].fillna("")
        conventions["usable"] = (
            conventions["latitude"].notna()
            & (conventions["is_online"] == 0)
            & (conventions["exclude_reason"] == "")
        )
        aliases = pd.read_csv(
            os.path.join(conDir, CON_FILES.aliases),
            encoding="utf-8-sig",
            keep_default_na=False
        )
        con.register("conv_df", conventions[["convention_id", "usable"]])
        con.register("alias_df", aliases[["alias_id", "sfw_only"]])
        con.sql(f"""
            CREATE TEMP TABLE ment AS
            SELECT * FROM read_parquet('{_sqlPath(saveDir, FILES.mentions)}')
        """)

        # Core users with a complete follow list
        step("core accounts", "SELECT COUNT(*) FROM accounts WHERE is_core")
        con.sql("""
            CREATE TEMP TABLE u_core AS
            SELECT a.did, a.handle, a.display_name, a.followers_count, a.follows_count,
                   a.posts_count, a.created_at, a.labels
            FROM accounts a
            JOIN crawl_state c ON c.did = a.did AND c.task_type = 'follows' AND c.status = 'done'
            WHERE a.is_core
        """)
        step("core accounts with complete follow list", "SELECT COUNT(*) FROM u_core")
        con.sql("""
            CREATE TEMP TABLE n_posts AS
            SELECT author_did AS did, COUNT(*) AS n_posts_window FROM posts GROUP BY 1
        """)
        step("... with >= 1 post in the window", "SELECT COUNT(*) FROM u_core JOIN n_posts USING (did)")
        step(
            "... mentioning any convention",
            "SELECT COUNT(DISTINCT author_did) FROM ment WHERE author_did IN (SELECT did FROM u_core)"
        )

        # User-convention pairs
        con.sql("""
            CREATE TEMP TABLE uc AS
            SELECT m.author_did AS did, m.convention_id,
                   COUNT(*) AS n_posts,
                   COUNT(*) FILTER (WHERE a.sfw_only = 0) AS n_posts_strict,
                   COUNT(*) FILTER (WHERE NOT m.is_reply) AS n_posts_not_reply,
                   MIN(m.created_at) AS first_mention, MAX(m.created_at) AS last_mention
            FROM ment m
            JOIN alias_df a ON a.alias_id = m.alias_id
            JOIN conv_df c ON c.convention_id = m.convention_id AND c.usable
            WHERE m.author_did IN (SELECT did FROM u_core)
            GROUP BY ALL
        """)
        step("... mentioning a usable convention (located, not excluded)", "SELECT COUNT(DISTINCT did) FROM uc")
        bar.update(1)

        # Exclusions
        bar.set_description("Analysis set | exclusions")
        candidates = con.sql(
            "SELECT did, handle, labels FROM u_core WHERE did IN (SELECT did FROM uc)"
        ).df()
        candidates["exclude_reason"] = _excludeReasons(
            candidates, aliases, set(badLabels), excludeConventionAccounts
        )
        excluded = candidates[candidates["exclude_reason"] != ""]
        excluded[["did", "handle", "exclude_reason"]].to_csv(
            os.path.join(saveDir, FILES.excluded), index=False, encoding="utf-8-sig"
        )
        step(
            "  removed: moderation label (" + ", ".join(badLabels) + ")",
            int(excluded["exclude_reason"].str.startswith("label").sum())
        )
        step(
            "  removed: convention's own account (handle matches a convention)",
            int(excluded["exclude_reason"].str.startswith("convention_account").sum())
        )

        # V*: uid = row/column index of F and B
        keep = candidates.loc[
            candidates["exclude_reason"] == "", ["did"]
        ].sort_values("did").reset_index(drop=True)
        keep["uid"] = range(len(keep))
        con.register("keep_df", keep)
        con.sql("CREATE TEMP TABLE vstar AS SELECT did, uid::INTEGER AS uid FROM keep_df")
        nUsers = step("V* (analysis users)", "SELECT COUNT(*) FROM vstar")
        bar.update(1)

        # Conventions used
        bar.set_description("Analysis set | conventions")
        used = con.sql("""
            SELECT convention_id, COUNT(*) AS n_users, SUM(n_posts) AS n_posts,
                   COUNT(*) FILTER (WHERE n_posts_strict > 0) AS n_users_strict
            FROM uc WHERE did IN (SELECT did FROM vstar) GROUP BY 1
        """).df().merge(
            conventions, on="convention_id"
        ).sort_values("convention_id").reset_index(drop=True)
        used["conv_idx"] = range(len(used))
        used.rename(columns={"city_text": "location"})[[
            "conv_idx", "convention_id", "name", "latitude", "longitude", "location", "country",
            "rep_event_name", "rep_start_date", "max_edition_shift_km", "n_users", "n_users_strict", "n_posts"
        ]].to_csv(os.path.join(saveDir, FILES.conventions), index=False, encoding="utf-8-sig")
        con.register("used_df", used[["convention_id", "conv_idx"]])
        step("conventions with >= 1 V* user", len(used))
        bar.update(1)

        # B
        bar.set_description("Analysis set | B")
        con.sql(f"""
            COPY (
                SELECT v.uid, c.conv_idx::INTEGER AS conv_idx, uc.convention_id,
                       uc.n_posts, uc.n_posts_strict, uc.n_posts_not_reply,
                       uc.first_mention, uc.last_mention
                FROM uc JOIN vstar v USING (did) JOIN used_df c USING (convention_id)
                ORDER BY v.uid, conv_idx
            ) TO '{_sqlPath(saveDir, FILES.userConvention)}' (FORMAT parquet)
        """)
        step(
            "B non-zero entries (user-convention pairs)",
            "SELECT COUNT(*) FROM uc WHERE did IN (SELECT did FROM vstar)"
        )
        step(
            "B_strict non-zero entries (without bare abbreviations)",
            "SELECT COUNT(*) FROM uc WHERE did IN (SELECT did FROM vstar) AND n_posts_strict > 0"
        )
        bar.update(1)

        # F
        bar.set_description("Analysis set | F")
        con.sql("""
            CREATE TEMP TABLE fv AS
            SELECT s.uid AS src_uid, t.uid AS dst_uid
            FROM follows f
            JOIN vstar s ON s.did = f.follower_did
            JOIN vstar t ON t.did = f.followee_did
            WHERE f.source = 'follows' AND f.follower_did <> f.followee_did
        """)
        con.sql(f"""
            COPY (SELECT * FROM fv ORDER BY src_uid, dst_uid)
            TO '{_sqlPath(saveDir, FILES.follows)}' (FORMAT parquet)
        """)
        nEdges = step("F edges inside V* (directed)", "SELECT COUNT(*) FROM fv")
        step(
            "F mutual pairs inside V*",
            """SELECT COUNT(*) FROM fv a JOIN fv b
               ON a.src_uid = b.dst_uid AND a.dst_uid = b.src_uid AND a.src_uid < a.dst_uid"""
        )
        bar.update(1)

        # User table, with degrees in the whole core network for comparing V* with everyone else
        bar.set_description("Analysis set | users table")
        users = con.sql("""
            WITH out_core AS (
                SELECT follower_did AS did, COUNT(*) AS k FROM follows
                WHERE source = 'follows' AND follower_did IN (SELECT did FROM vstar)
                  AND followee_did IN (SELECT did FROM u_core)
                GROUP BY 1
            ), in_core AS (
                SELECT followee_did AS did, COUNT(*) AS k FROM follows
                WHERE source = 'follows' AND followee_did IN (SELECT did FROM vstar)
                  AND follower_did IN (SELECT did FROM u_core)
                GROUP BY 1
            ), b AS (
                SELECT did, COUNT(*) AS n_conventions, SUM(n_posts) AS n_mention_posts
                FROM uc GROUP BY 1
            )
            SELECT v.uid, v.did, u.handle, u.display_name, u.followers_count, u.follows_count,
                   u.posts_count, u.created_at, coalesce(p.n_posts_window, 0) AS n_posts_window,
                   b.n_conventions, b.n_mention_posts,
                   coalesce(oc.k, 0) AS out_deg_core, coalesce(ic.k, 0) AS in_deg_core,
                   coalesce(o.k, 0) AS out_deg_vstar, coalesce(i.k, 0) AS in_deg_vstar
            FROM vstar v
            JOIN u_core u USING (did)
            LEFT JOIN n_posts p USING (did)
            LEFT JOIN b USING (did)
            LEFT JOIN out_core oc USING (did)
            LEFT JOIN in_core ic USING (did)
            LEFT JOIN (SELECT src_uid AS uid, COUNT(*) AS k FROM fv GROUP BY 1) o USING (uid)
            LEFT JOIN (SELECT dst_uid AS uid, COUNT(*) AS k FROM fv GROUP BY 1) i USING (uid)
            ORDER BY v.uid
        """).df()
        users.to_parquet(os.path.join(saveDir, FILES.users), index=False)
        step(
            "V* users with no F edge inside V* (isolated in F)",
            int(((users["out_deg_vstar"] == 0) & (users["in_deg_vstar"] == 0)).sum())
        )
        step("V* users mentioning exactly 1 convention", int((users["n_conventions"] == 1).sum()))
        step("V* users mentioning >= 2 conventions", int((users["n_conventions"] >= 2).sum()))
        followsCollected = con.sql(
            "SELECT MIN(collected_at)::VARCHAR, MAX(collected_at)::VARCHAR FROM follows"
        ).fetchall()[0]
        con.close()
        bar.update(1)
        bar.set_description("Analysis set")

    summary = pd.DataFrame(steps, columns=["step", "count"])
    _writeSummary(
        os.path.join(saveDir, FILES.summary),
        summary, used, getPostsWindow(dbPath), followsCollected,
        nEdges / (nUsers * (nUsers - 1)) if nUsers > 1 else float("nan")
    )

    return summary

# Path inside SQL: forward slashes
def _sqlPath(*parts: str) -> str:
    return os.path.join(*parts).replace(os.sep, "/")

# "label:<labels>" / "convention_account:<convention_id>" / ""
def _excludeReasons(
    candidates: pd.DataFrame,
    aliases: pd.DataFrame,
    badLabels: set,
    excludeConventionAccounts: bool
) -> pd.Series:
    labelFlag = candidates["labels"].apply(
        lambda ls: ";".join(sorted(set(ls) & badLabels)) if ls is not None else ""
    )

    # Bare abbreviations (sfw_only) are case-sensitive and never match a handle
    named = aliases[aliases["sfw_only"] != 1]
    aliasRe = re.compile(
        "|".join(f"(?P<a{a}>{p})" for a, p in zip(named["alias_id"], named["pattern"])),
        re.I | re.A
    )
    conventionOf = {f"a{a}": c for a, c in zip(named["alias_id"], named["convention_id"])}
    
    def handleConvention(handle) -> str:
        match = aliasRe.search(handle or "")
        if match and match.lastgroup:
            return conventionOf[match.lastgroup]
        return ""
    handleFlag = candidates["handle"].apply(handleConvention)

    reasons = pd.Series("", index=candidates.index)
    if excludeConventionAccounts:
        reasons[handleFlag != ""] = "convention_account:" + handleFlag
    reasons[labelFlag != ""] = "label:" + labelFlag # Labels take precedence

    return reasons

def _writeSummary(
    path: str,
    summary: pd.DataFrame,
    used: pd.DataFrame,
    window: tuple,
    followsCollected: tuple,
    density: float
) -> None:
    lines = [
        "# Analysis set summary", "",
        f"Posts window: {window[0]} to {window[1]}; "
        f"follow lists collected {followsCollected[0]} to {followsCollected[1]}.", "",
        "| Step | Count |", "|---|---:|"
    ]
    lines += [f"| {step} | {n:,} |" for step, n in zip(summary["step"], summary["count"])]
    lines += [
        "", f"Density of F: {density:.6f}", "",
        "## Top conventions by V* users", "",
        "| Convention | Users | Users (strict) |", "|---|---:|---:|"
    ]
    top = used.sort_values("n_users", ascending=False).head(30)
    lines += [f"| {r.name} | {r.n_users:,} | {r.n_users_strict:,} |" for r in top.itertuples()]

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
