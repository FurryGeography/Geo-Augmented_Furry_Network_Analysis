from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import duckdb

DEFAULT_DB_CANDIDATES = (
    "data/furry_500k_final.duckdb",
    "data/furry_200k.duckdb",
    "data/furry_50k.duckdb",
    "data/furry_lab.duckdb",
)


def parse_identifier(raw: str) -> tuple[str, str]:
    cleaned = raw.strip()
    if cleaned.startswith(("http://", "https://")):
        parsed = urlparse(cleaned)
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] == "profile":
            cleaned = parts[1]
        elif parts:
            cleaned = parts[-1]
    cleaned = cleaned.lstrip("@").strip().rstrip("/")
    if cleaned.startswith("did:"):
        return "did", cleaned
    return "handle", cleaned.lower()


def resolve_db_path(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit)
        if not path.exists():
            raise FileNotFoundError(f"Database not found: {path}")
        if path.with_suffix(path.suffix + ".wal").exists():
            raise RuntimeError(f"Refusing to open database with active WAL file: {path}")
        return path

    for candidate in DEFAULT_DB_CANDIDATES:
        path = Path(candidate)
        if path.exists() and not path.with_suffix(path.suffix + ".wal").exists():
            return path
    raise FileNotFoundError(
        f"No readable DuckDB found in default locations: {', '.join(DEFAULT_DB_CANDIDATES)}"
    )


def fetch_dicts(con: duckdb.DuckDBPyConnection, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def find_account(
    con: duckdb.DuckDBPyConnection,
    kind: str,
    identifier: str,
) -> tuple[dict[str, Any] | None, str | None, list[dict[str, Any]]]:
    if kind == "did":
        rows = fetch_dicts(con, "SELECT * FROM accounts WHERE did = ?", [identifier])
        if rows:
            return rows[0], "exact_did", []
        return None, None, []

    rows = fetch_dicts(con, "SELECT * FROM accounts WHERE lower(handle) = ?", [identifier])
    if rows:
        return rows[0], "exact_handle", []

    if "." not in identifier:
        bsky_handle = f"{identifier}.bsky.social"
        rows = fetch_dicts(con, "SELECT * FROM accounts WHERE lower(handle) = ?", [bsky_handle])
        if rows:
            return rows[0], "bsky_social_handle", []

    pattern = f"%{identifier}%"
    fuzzy = fetch_dicts(
        con,
        """
        SELECT did, handle, display_name, is_core, hop, followers_count, follows_count, posts_count
        FROM accounts
        WHERE lower(coalesce(handle, '')) LIKE ?
           OR lower(coalesce(display_name, '')) LIKE ?
           OR lower(coalesce(description, '')) LIKE ?
        ORDER BY is_core DESC NULLS LAST, followers_count DESC NULLS LAST
        LIMIT 20
        """,
        [pattern, pattern, pattern],
    )
    return None, None, fuzzy


def check_earlier_50k(did: str, current_db: Path) -> dict[str, Any] | None:
    db50 = Path("data/furry_50k.duckdb")
    if not db50.exists() or db50.resolve() == current_db.resolve():
        return None
    if db50.with_suffix(db50.suffix + ".wal").exists():
        return None
    try:
        with duckdb.connect(str(db50), read_only=True) as con50:
            rows = fetch_dicts(
                con50,
                "SELECT did, handle, is_core, hop, profile_fetched_at FROM accounts WHERE did = ?",
                [did],
            )
            return rows[0] if rows else None
    except duckdb.Error:
        return None


def collect_user_report(
    con: duckdb.DuckDBPyConnection,
    did: str,
    account: dict[str, Any] | None,
    *,
    skip_text_scan: bool,
    list_edges: str | None,
) -> dict[str, Any]:
    crawl_state = fetch_dicts(
        con,
        "SELECT * FROM crawl_state WHERE did = ? ORDER BY task_type",
        [did],
    )

    out_summary = fetch_dicts(
        con,
        """
        SELECT
            COUNT(*) AS total_outgoing_edges,
            COUNT(a.did) AS target_in_accounts,
            COUNT(*) FILTER (WHERE a.is_core) AS target_in_core,
            MIN(f.collected_at) AS min_collected_at,
            MAX(f.collected_at) AS max_collected_at
        FROM follows f
        LEFT JOIN accounts a ON a.did = f.followee_did
        WHERE f.follower_did = ?
        """,
        [did],
    )[0]

    in_summary = fetch_dicts(
        con,
        """
        SELECT
            COUNT(*) AS total_incoming_edges,
            COUNT(a.did) AS follower_in_accounts,
            COUNT(*) FILTER (WHERE a.is_core) AS follower_in_core,
            MIN(f.collected_at) AS min_collected_at,
            MAX(f.collected_at) AS max_collected_at
        FROM follows f
        LEFT JOIN accounts a ON a.did = f.follower_did
        WHERE f.followee_did = ?
        """,
        [did],
    )[0]

    mutual_row = con.execute(
        """
        SELECT COUNT(*)
        FROM follows f1
        JOIN follows f2
          ON f1.follower_did = f2.followee_did
         AND f1.followee_did = f2.follower_did
        WHERE f1.follower_did = ?
        """,
        [did],
    ).fetchone()
    mutual_count = int(mutual_row[0]) if mutual_row is not None else 0

    out_by_hop = fetch_dicts(
        con,
        """
        SELECT a.is_core, a.hop, COUNT(*) AS cnt
        FROM follows f
        LEFT JOIN accounts a ON a.did = f.followee_did
        WHERE f.follower_did = ?
        GROUP BY 1, 2
        ORDER BY 1 DESC NULLS LAST, 2 NULLS LAST
        """,
        [did],
    )

    in_by_hop = fetch_dicts(
        con,
        """
        SELECT
            a.hop,
            COUNT(*) AS cnt,
            COUNT(*) FILTER (WHERE EXISTS (
                SELECT 1 FROM follows f2
                WHERE f2.follower_did = ? AND f2.followee_did = f.follower_did
            )) AS mutual_cnt
        FROM follows f
        LEFT JOIN accounts a ON a.did = f.follower_did
        WHERE f.followee_did = ?
        GROUP BY 1
        ORDER BY 1 NULLS LAST
        """,
        [did, did],
    )

    neighbor_langs = fetch_dicts(
        con,
        """
        WITH target_neighbors AS (
            SELECT follower_did AS did, 'incoming' AS rel FROM follows WHERE followee_did = ?
            UNION ALL
            SELECT followee_did AS did, 'outgoing' AS rel FROM follows WHERE follower_did = ?
            UNION ALL
            SELECT f1.followee_did AS did, 'mutual' AS rel
            FROM follows f1
            JOIN follows f2
              ON f1.follower_did = f2.followee_did
             AND f1.followee_did = f2.follower_did
            WHERE f1.follower_did = ?
        ),
        distinct_dids AS (SELECT DISTINCT did FROM target_neighbors),
        primary_lang AS (
            SELECT author_did AS did, lang
            FROM (
                SELECT
                    p.author_did,
                    lower(split_part(l.lang, '-', 1)) AS lang,
                    ROW_NUMBER() OVER (
                        PARTITION BY p.author_did
                        ORDER BY COUNT(*) DESC, lower(split_part(l.lang, '-', 1))
                    ) AS rn
                FROM posts p
                JOIN distinct_dids d ON d.did = p.author_did
                CROSS JOIN UNNEST(p.langs) AS l(lang)
                WHERE len(p.langs) > 0 AND l.lang IS NOT NULL AND l.lang != ''
                GROUP BY 1, 2
            )
            WHERE rn = 1
        )
        SELECT tn.rel, coalesce(pl.lang, '(none)') AS primary_lang, COUNT(*) AS cnt
        FROM target_neighbors tn
        LEFT JOIN primary_lang pl ON pl.did = tn.did
        GROUP BY 1, 2
        ORDER BY 1, 3 DESC
        """,
        [did, did, did],
    )

    top_incoming = fetch_dicts(
        con,
        """
        SELECT
            a.did, a.handle, a.display_name, a.followers_count, a.is_core, a.hop,
            EXISTS (
                SELECT 1 FROM follows f2
                WHERE f2.follower_did = ? AND f2.followee_did = f.follower_did
            ) AS is_mutual
        FROM follows f
        LEFT JOIN accounts a ON a.did = f.follower_did
        WHERE f.followee_did = ?
        ORDER BY a.followers_count DESC NULLS LAST
        LIMIT 10
        """,
        [did, did],
    )

    top_outgoing = fetch_dicts(
        con,
        """
        SELECT
            coalesce(a.did, f.followee_did) AS did,
            a.handle, a.display_name, a.followers_count, a.is_core, a.hop,
            EXISTS (
                SELECT 1 FROM follows f2
                WHERE f2.follower_did = f.followee_did AND f2.followee_did = ?
            ) AS is_mutual
        FROM follows f
        LEFT JOIN accounts a ON a.did = f.followee_did
        WHERE f.follower_did = ?
        ORDER BY a.followers_count DESC NULLS LAST
        LIMIT 10
        """,
        [did, did],
    )

    authored_summary = fetch_dicts(
        con,
        """
        SELECT
            COUNT(*) AS total_posts,
            MIN(created_at) AS min_created_at,
            MAX(created_at) AS max_created_at,
            COUNT(*) FILTER (WHERE reply_parent_uri IS NULL AND quote_uri IS NULL) AS original_posts,
            COUNT(*) FILTER (WHERE reply_parent_uri IS NOT NULL) AS reply_posts,
            COUNT(*) FILTER (WHERE quote_uri IS NOT NULL) AS quote_posts,
            COUNT(*) FILTER (WHERE has_media) AS with_media,
            coalesce(SUM(like_count), 0) AS sum_likes,
            MAX(like_count) AS max_likes,
            MEDIAN(like_count) AS median_likes,
            coalesce(SUM(repost_count), 0) AS sum_reposts,
            MAX(repost_count) AS max_reposts,
            coalesce(SUM(reply_count), 0) AS sum_replies,
            coalesce(SUM(quote_count), 0) AS sum_quotes
        FROM posts
        WHERE author_did = ?
        """,
        [did],
    )[0]

    authored_details: dict[str, Any] = {}
    if authored_summary["total_posts"] > 0:
        authored_details["langs"] = fetch_dicts(
            con,
            """
            SELECT lower(split_part(lang, '-', 1)) AS lang, COUNT(*) AS cnt
            FROM posts, UNNEST(langs) AS t(lang)
            WHERE author_did = ? AND lang IS NOT NULL AND lang != ''
            GROUP BY 1 ORDER BY 2 DESC
            LIMIT 10
            """,
            [did],
        )
        authored_details["embed_types"] = fetch_dicts(
            con,
            """
            SELECT coalesce(embed_type, '(none)') AS embed_type, COUNT(*) AS cnt
            FROM posts
            WHERE author_did = ?
            GROUP BY 1 ORDER BY 2 DESC
            """,
            [did],
        )
        authored_details["top_tags"] = fetch_dicts(
            con,
            """
            SELECT lower(tag) AS tag, COUNT(*) AS cnt
            FROM posts, UNNEST(tags) AS t(tag)
            WHERE author_did = ? AND tag IS NOT NULL AND tag != ''
            GROUP BY 1 ORDER BY 2 DESC
            LIMIT 15
            """,
            [did],
        )
        authored_details["top_posts_by_likes"] = fetch_dicts(
            con,
            """
            SELECT uri, created_at, left(text, 240) AS text_preview, langs, embed_type,
                   like_count, repost_count, reply_count, quote_count,
                   reply_parent_uri IS NOT NULL AS is_reply,
                   quote_uri IS NOT NULL AS is_quote
            FROM posts
            WHERE author_did = ?
            ORDER BY like_count DESC NULLS LAST, created_at DESC NULLS LAST
            LIMIT 5
            """,
            [did],
        )
        authored_details["recent_posts"] = fetch_dicts(
            con,
            """
            SELECT uri, created_at, left(text, 240) AS text_preview, langs, embed_type,
                   like_count, repost_count, reply_count, quote_count,
                   reply_parent_uri IS NOT NULL AS is_reply,
                   quote_uri IS NOT NULL AS is_quote
            FROM posts
            WHERE author_did = ?
            ORDER BY created_at DESC NULLS LAST
            LIMIT 5
            """,
            [did],
        )

    prefix = f"at://{did}/"
    handle_lower = (account.get("handle") or "").lower() if account else ""
    text_clause = (
        "COUNT(*) FILTER (WHERE author_did != ? AND contains(lower(text), ?)) AS text_handle_mentions,"
        if (handle_lower and not skip_text_scan)
        else "NULL::BIGINT AS text_handle_mentions,"
    )
    ref_params: list[Any] = [
        did,
        did,
        did,
        did,
        did,
        prefix,
        did,
        prefix,
        did,
        prefix,
        did,
        prefix,
        did,
        prefix,
        did,
        did,
        prefix,
        prefix,
        prefix,
    ]
    if handle_lower and not skip_text_scan:
        ref_params.extend([did, handle_lower])

    interactions_by_others = fetch_dicts(
        con,
        f"""
        SELECT
            COUNT(*) FILTER (WHERE author_did != ? AND list_contains(mention_dids, ?)) AS mentioned_in_posts,
            COUNT(DISTINCT author_did) FILTER (WHERE author_did != ? AND list_contains(mention_dids, ?)) AS mentioned_by_unique_authors,
            COUNT(*) FILTER (WHERE author_did != ? AND starts_with(coalesce(reply_parent_uri, ''), ?)) AS direct_replies_to_user,
            COUNT(DISTINCT author_did) FILTER (WHERE author_did != ? AND starts_with(coalesce(reply_parent_uri, ''), ?)) AS direct_repliers_unique,
            COUNT(*) FILTER (WHERE author_did != ? AND starts_with(coalesce(reply_root_uri, ''), ?)) AS thread_replies_under_user,
            COUNT(*) FILTER (WHERE author_did != ? AND starts_with(coalesce(quote_uri, ''), ?)) AS quotes_of_user,
            COUNT(DISTINCT author_did) FILTER (WHERE author_did != ? AND starts_with(coalesce(quote_uri, ''), ?)) AS quoters_unique,
            COUNT(*) FILTER (WHERE author_did != ? AND (
                list_contains(mention_dids, ?)
                OR starts_with(coalesce(reply_parent_uri, ''), ?)
                OR starts_with(coalesce(reply_root_uri, ''), ?)
                OR starts_with(coalesce(quote_uri, ''), ?)
            )) AS total_other_posts_referencing_user,
            {text_clause}
            COUNT(*) FILTER (WHERE author_did = ? AND list_contains(mention_dids, ?)) AS self_mentions
        FROM posts
        """,
        ref_params + [did, did],
    )[0]

    top_interactors: list[dict[str, Any]] = []
    if interactions_by_others["total_other_posts_referencing_user"] > 0:
        top_interactors = fetch_dicts(
            con,
            """
            SELECT
                p.author_did AS did,
                a.handle,
                a.display_name,
                COUNT(*) AS interaction_posts,
                COUNT(*) FILTER (WHERE list_contains(p.mention_dids, ?)) AS mentions,
                COUNT(*) FILTER (WHERE starts_with(coalesce(p.reply_parent_uri, ''), ?)) AS direct_replies,
                COUNT(*) FILTER (WHERE starts_with(coalesce(p.quote_uri, ''), ?)) AS quotes
            FROM posts p
            LEFT JOIN accounts a ON a.did = p.author_did
            WHERE p.author_did != ?
              AND (
                  list_contains(p.mention_dids, ?)
                  OR starts_with(coalesce(p.reply_parent_uri, ''), ?)
                  OR starts_with(coalesce(p.reply_root_uri, ''), ?)
                  OR starts_with(coalesce(p.quote_uri, ''), ?)
              )
            GROUP BY 1, 2, 3
            ORDER BY 4 DESC
            LIMIT 10
            """,
            [did, prefix, prefix, did, did, prefix, prefix, prefix],
        )

    edges_export: dict[str, list[dict[str, Any]]] = {}
    if list_edges:
        want = {"incoming", "outgoing", "mutual"} if list_edges == "all" else {list_edges}
        if "incoming" in want:
            edges_export["incoming"] = fetch_dicts(
                con,
                """
                SELECT
                    f.follower_did AS did, a.handle, a.display_name, a.followers_count, a.is_core, a.hop,
                    EXISTS (
                        SELECT 1 FROM follows f2
                        WHERE f2.follower_did = ? AND f2.followee_did = f.follower_did
                    ) AS is_mutual
                FROM follows f
                LEFT JOIN accounts a ON a.did = f.follower_did
                WHERE f.followee_did = ?
                ORDER BY a.followers_count DESC NULLS LAST
                """,
                [did, did],
            )
        if "outgoing" in want:
            edges_export["outgoing"] = fetch_dicts(
                con,
                """
                SELECT
                    f.followee_did AS did, a.handle, a.display_name, a.followers_count, a.is_core, a.hop,
                    EXISTS (
                        SELECT 1 FROM follows f2
                        WHERE f2.follower_did = f.followee_did AND f2.followee_did = ?
                    ) AS is_mutual
                FROM follows f
                LEFT JOIN accounts a ON a.did = f.followee_did
                WHERE f.follower_did = ?
                ORDER BY a.followers_count DESC NULLS LAST
                """,
                [did, did],
            )
        if "mutual" in want:
            edges_export["mutual"] = fetch_dicts(
                con,
                """
                SELECT
                    f1.followee_did AS did, a.handle, a.display_name, a.followers_count, a.is_core, a.hop
                FROM follows f1
                JOIN follows f2
                  ON f1.follower_did = f2.followee_did
                 AND f1.followee_did = f2.follower_did
                LEFT JOIN accounts a ON a.did = f1.followee_did
                WHERE f1.follower_did = ?
                ORDER BY a.followers_count DESC NULLS LAST
                """,
                [did],
            )

    result: dict[str, Any] = {
        "crawl_state": crawl_state,
        "follows": {
            "outgoing": out_summary,
            "incoming": in_summary,
            "mutual_edges": mutual_count,
            "outgoing_by_hop": out_by_hop,
            "incoming_by_hop": in_by_hop,
            "neighbor_primary_langs": neighbor_langs,
            "top_incoming": top_incoming,
            "top_outgoing": top_outgoing,
        },
        "posts": {
            "authored_summary": authored_summary,
            **authored_details,
            "interactions_by_others": interactions_by_others,
            "top_interactors": top_interactors,
        },
    }
    if edges_export:
        result["edges_export"] = edges_export
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Look up a Bluesky user in a furry-geography DuckDB.")
    parser.add_argument("identifier", help="Bluesky profile URL, DID (did:...), or handle")
    parser.add_argument("--db", help="Explicit path to a completed read-only DuckDB file")
    parser.add_argument("--threads", type=int, default=4, help="DuckDB query thread count")
    parser.add_argument("--skip-text-scan", action="store_true", help="Skip full-text handle scan on posts.text")
    parser.add_argument(
        "--list-edges",
        choices=("incoming", "outgoing", "mutual", "all"),
        help="Include full follower/followee/mutual lists in output",
    )
    args = parser.parse_args()

    try:
        db_path = resolve_db_path(args.db)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    kind, identifier = parse_identifier(args.identifier)

    with duckdb.connect(str(db_path), read_only=True) as con:
        con.execute(f"SET threads={max(1, args.threads)}")
        meta = dict(con.execute("SELECT key, value FROM crawl_meta").fetchall())
        account, match_type, fuzzy = find_account(con, kind, identifier)

        output: dict[str, Any] = {
            "db_path": str(db_path),
            "crawl_meta": {
                "target_accounts": meta.get("target_accounts"),
                "cutoff_at": meta.get("cutoff_at"),
                "window_end_at": meta.get("window_end_at"),
                "days": meta.get("days"),
                "max_follows_pages": meta.get("max_follows_pages"),
                "max_posts_pages": meta.get("max_posts_pages"),
                "finished_at": meta.get("finished_at"),
            },
            "query": {"raw": args.identifier, "parsed_kind": kind, "parsed_value": identifier},
            "found_in_accounts": account is not None,
            "match_type": match_type,
            "account": account,
        }

        target_did = account["did"] if account else (identifier if kind == "did" else None)
        if target_did:
            output["in_50k_db"] = check_earlier_50k(target_did, db_path)
            output.update(
                collect_user_report(
                    con,
                    target_did,
                    account,
                    skip_text_scan=args.skip_text_scan,
                    list_edges=args.list_edges,
                )
            )
            has_any_data = (
                account is not None
                or bool(output["crawl_state"])
                or output["follows"]["outgoing"]["total_outgoing_edges"] > 0
                or output["follows"]["incoming"]["total_incoming_edges"] > 0
                or output["posts"]["authored_summary"]["total_posts"] > 0
                or output["posts"]["interactions_by_others"]["total_other_posts_referencing_user"] > 0
            )
            output["found_anywhere"] = has_any_data
        else:
            output["found_anywhere"] = False
            output["fuzzy_matches"] = fuzzy

    print(json.dumps(output, default=str, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
