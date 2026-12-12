from __future__ import annotations

import argparse
import asyncio
import json
import logging
from pathlib import Path

from furry_geography_lab.collector import CrawlConfig, DEFAULT_SEEDS, run_experiment
from furry_geography_lab.db import compact_sharded_workspace, init_sharded_workspace


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="furry-geography-lab",
        description="Crawlee + DuckDB/Parquet Bluesky furry graph & posts collector",
    )
    parser.add_argument("--db", type=Path, default=Path("data/furry_lab.duckdb"))
    parser.add_argument(
        "--shards-dir",
        type=Path,
        default=None,
        help="Write follows & posts to append-only ZSTD Parquet shards under this directory",
    )
    parser.add_argument(
        "--init-from",
        type=Path,
        default=None,
        help="Initialize a new sharded workspace (--db + --shards-dir) from an existing DuckDB (read-only)",
    )
    parser.add_argument(
        "--init-only",
        action="store_true",
        help="Exit right after --init-from completes without starting the crawl",
    )
    parser.add_argument(
        "--compact-to",
        type=Path,
        default=None,
        help="Compact & deduplicate --db + --shards-dir into a clean analytics DuckDB and exit",
    )
    parser.add_argument("--target-accounts", type=int, default=1000)
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--max-follows-pages", type=int, default=5, help="Page cap per account (-1 = unlimited, 0 = skip)")
    parser.add_argument("--max-posts-pages", type=int, default=5, help="Page cap per account (-1 = unlimited, 0 = skip)")
    parser.add_argument("--max-concurrency", type=int, default=20)
    parser.add_argument("--max-rpm", type=int, default=1800)
    parser.add_argument("--seeds", nargs="*", default=None)
    parser.add_argument("--skip-posts", action="store_true")
    parser.add_argument(
        "--resume-truncated",
        action="store_true",
        help="Allow expanding page budgets and resume truncated accounts from saved crawl_state cursors",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Also retry accounts previously marked failed in crawl_state",
    )
    parser.add_argument("--epoch-request-budget", type=int, default=50_000)
    parser.add_argument("--window-size", type=int, default=500)
    parser.add_argument("--status-host", type=str, default="127.0.0.1")
    parser.add_argument("--status-port", type=int, default=8765, help="Built-in Web monitor port (0 to disable)")
    parser.add_argument("--memory-limit", type=str, default="8GB")
    parser.add_argument("--db-threads", type=int, default=8)
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("crawlee").setLevel(logging.ERROR)

    if args.compact_to is not None:
        if args.shards_dir is None:
            parser.error("--compact-to requires --shards-dir")
        summary = compact_sharded_workspace(
            args.db,
            args.shards_dir,
            args.compact_to,
            memory_limit=args.memory_limit,
            threads=args.db_threads,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.init_from is not None:
        if args.shards_dir is None:
            parser.error("--init-from requires --shards-dir")
        init_summary = init_sharded_workspace(
            args.init_from,
            args.db,
            args.shards_dir,
            memory_limit=args.memory_limit,
            threads=args.db_threads,
        )
        logging.getLogger("furry_geography_lab").info(
            "Initialized sharded workspace from %s -> %s (%s)",
            args.init_from,
            args.db,
            json.dumps(init_summary, ensure_ascii=False),
        )
        if args.init_only:
            print(json.dumps(init_summary, ensure_ascii=False, indent=2))
            return

    cfg = CrawlConfig(
        db_path=args.db,
        shards_dir=args.shards_dir,
        seeds=tuple(args.seeds) if args.seeds else DEFAULT_SEEDS,
        target_accounts=args.target_accounts,
        days=args.days,
        max_follows_pages=args.max_follows_pages,
        max_posts_pages=args.max_posts_pages,
        max_concurrency=args.max_concurrency,
        max_rpm=args.max_rpm,
        skip_posts=args.skip_posts,
        resume_truncated=args.resume_truncated,
        retry_failed=args.retry_failed,
        epoch_request_budget=args.epoch_request_budget,
        window_size=args.window_size,
        status_host=args.status_host,
        status_port=args.status_port,
        memory_limit=args.memory_limit,
        db_threads=args.db_threads,
    )
    summary = asyncio.run(run_experiment(cfg))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
