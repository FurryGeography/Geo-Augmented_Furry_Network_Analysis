from __future__ import annotations

import asyncio
import json
import os
import queue
import re
import threading
import time
from collections.abc import Sequence
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS crawl_meta (
    key VARCHAR PRIMARY KEY,
    value VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS accounts (
    did VARCHAR PRIMARY KEY,
    handle VARCHAR,
    display_name VARCHAR,
    description VARCHAR,
    followers_count INTEGER,
    follows_count INTEGER,
    posts_count INTEGER,
    created_at TIMESTAMPTZ,
    indexed_at TIMESTAMPTZ,
    labels VARCHAR[],
    is_core BOOLEAN DEFAULT FALSE,
    hop TINYINT,
    discovery_score DOUBLE,
    fetch_status VARCHAR,
    profile_fetched_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS follows (
    follower_did VARCHAR NOT NULL,
    followee_did VARCHAR NOT NULL,
    source VARCHAR NOT NULL,
    collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (follower_did, followee_did)
);

CREATE TABLE IF NOT EXISTS posts (
    uri VARCHAR PRIMARY KEY,
    cid VARCHAR,
    author_did VARCHAR NOT NULL,
    created_at TIMESTAMPTZ,
    indexed_at TIMESTAMPTZ,
    text VARCHAR,
    langs VARCHAR[],
    reply_root_uri VARCHAR,
    reply_parent_uri VARCHAR,
    quote_uri VARCHAR,
    has_media BOOLEAN DEFAULT FALSE,
    embed_type VARCHAR,
    alt_texts VARCHAR[],
    mention_dids VARCHAR[],
    tags VARCHAR[],
    like_count INTEGER,
    repost_count INTEGER,
    reply_count INTEGER,
    quote_count INTEGER,
    collected_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS crawl_state (
    did VARCHAR NOT NULL,
    task_type VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    cursor VARCHAR,
    pages_fetched INTEGER DEFAULT 0,
    items_fetched INTEGER DEFAULT 0,
    last_error VARCHAR,
    updated_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (did, task_type)
);
"""

_TS = pa.timestamp("us", tz="UTC")
_STR_LIST = pa.list_(pa.string())

_SCHEMA_META = pa.schema([("key", pa.string()), ("value", pa.string())])

_SCHEMA_ACCOUNTS = pa.schema(
    [
        ("did", pa.string()),
        ("handle", pa.string()),
        ("display_name", pa.string()),
        ("description", pa.string()),
        ("followers_count", pa.int32()),
        ("follows_count", pa.int32()),
        ("posts_count", pa.int32()),
        ("created_at", _TS),
        ("indexed_at", _TS),
        ("labels", _STR_LIST),
        ("is_core", pa.bool_()),
        ("hop", pa.int8()),
        ("discovery_score", pa.float64()),
        ("fetch_status", pa.string()),
        ("profile_fetched_at", _TS),
    ]
)

_SCHEMA_FOLLOWS = pa.schema(
    [
        ("follower_did", pa.string()),
        ("followee_did", pa.string()),
        ("source", pa.string()),
        ("collected_at", _TS),
    ]
)

_SCHEMA_POSTS = pa.schema(
    [
        ("uri", pa.string()),
        ("cid", pa.string()),
        ("author_did", pa.string()),
        ("created_at", _TS),
        ("indexed_at", _TS),
        ("text", pa.string()),
        ("langs", _STR_LIST),
        ("reply_root_uri", pa.string()),
        ("reply_parent_uri", pa.string()),
        ("quote_uri", pa.string()),
        ("has_media", pa.bool_()),
        ("embed_type", pa.string()),
        ("alt_texts", _STR_LIST),
        ("mention_dids", _STR_LIST),
        ("tags", _STR_LIST),
        ("like_count", pa.int32()),
        ("repost_count", pa.int32()),
        ("reply_count", pa.int32()),
        ("quote_count", pa.int32()),
        ("collected_at", _TS),
    ]
)

_SCHEMA_STATE = pa.schema(
    [
        ("did", pa.string()),
        ("task_type", pa.string()),
        ("status", pa.string()),
        ("cursor", pa.string()),
        ("pages_fetched", pa.int32()),
        ("items_fetched", pa.int32()),
        ("last_error", pa.string()),
        ("updated_at", _TS),
    ]
)

_PART_RE = re.compile(r"^part-(\d+)\.parquet$")


def _rows_to_arrow(rows: list[tuple[Any, ...]], schema: pa.Schema) -> pa.Table:
    cols = list(zip(*rows))
    arrays = [
        pa.array(col, type=field.type)
        for col, field in zip(cols, schema, strict=True)
    ]
    return pa.Table.from_arrays(arrays, schema=schema)


def _scan_parquet_dir(directory: Path) -> tuple[int, int, int]:
    """Return (next_part_seq, file_count, total_rows), cleaning leftover .tmp files."""
    directory.mkdir(parents=True, exist_ok=True)
    max_seq = 0
    files = 0
    rows = 0
    for entry in os.scandir(directory):
        if not entry.is_file():
            continue
        if entry.name.endswith(".tmp.parquet"):
            try:
                os.unlink(entry.path)
            except OSError:
                pass
            continue
        if not entry.name.endswith(".parquet"):
            continue
        files += 1
        m = _PART_RE.match(entry.name)
        if m:
            max_seq = max(max_seq, int(m.group(1)))
        try:
            rows += pq.read_metadata(entry.path).num_rows
        except Exception:
            pass
    return max_seq + 1, files, rows


def _write_parquet_atomic(directory: Path, seq: int, table: pa.Table) -> Path:
    final_path = directory / f"part-{seq:06d}.parquet"
    tmp_path = directory / f".part-{seq:06d}.tmp.parquet"
    pq.write_table(table, tmp_path, compression="zstd")
    os.replace(tmp_path, final_path)
    return final_path


def _sql_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _scalar_int(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = con.execute(sql).fetchone()
    assert row is not None
    return int(row[0])


@dataclass(slots=True)
class _WriteOp:
    kind: str
    rows: list[tuple[Any, ...]]


@dataclass(slots=True)
class _ControlOp:
    kind: str  # flush | query | execute | executemany | shard_counts | close
    future: Future[Any]
    sql: str | None = None
    params: Sequence[Any] | None = None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DuckDBWriter:
    """Single-writer serialized DuckDB engine with optional append-only Parquet sharding.

    When ``shards_dir`` is provided, ``follows`` and ``posts`` rows are written to atomic
    ZSTD Parquet shards instead of ART-indexed DuckDB tables, eliminating primary-key index
    bloat at 100M+ row scale while keeping ``crawl_state`` strictly committed *after* the
    corresponding shard files are safely renamed onto disk.
    """

    def __init__(
        self,
        db_path: str | Path,
        *,
        shards_dir: str | Path | None = None,
        batch_size: int = 10_000,
        flush_interval: float = 1.0,
        shard_follows_rows: int = 250_000,
        shard_posts_rows: int = 50_000,
        shard_flush_interval: float = 30.0,
        memory_limit: str = "8GB",
        threads: int = 8,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.shards_dir = Path(shards_dir) if shards_dir is not None else None
        self._batch_size = batch_size
        self._flush_interval = flush_interval
        self._shard_follows_rows = shard_follows_rows
        self._shard_posts_rows = shard_posts_rows
        self._shard_flush_interval = shard_flush_interval
        self._memory_limit = memory_limit
        self._threads = threads

        self._queue: queue.Queue[_WriteOp | _ControlOp] = queue.Queue()
        self._ready = threading.Event()
        self._init_error: BaseException | None = None
        self._thread = threading.Thread(
            target=self._run,
            name="duckdb-single-writer",
            daemon=False,
        )
        self._thread.start()
        self._ready.wait()
        if self._init_error is not None:
            raise self._init_error

    def _run(self) -> None:
        con: duckdb.DuckDBPyConnection | None = None
        follows_dir: Path | None = None
        posts_dir: Path | None = None
        follows_seq = 1
        posts_seq = 1
        follows_shard_files = 0
        posts_shard_files = 0
        follows_shard_rows = 0
        posts_shard_rows = 0
        has_db_follows = False
        has_db_posts = False
        db_follows_rows = 0
        db_posts_rows = 0

        try:
            con = duckdb.connect(str(self.db_path))
            con.execute(f"PRAGMA memory_limit={_sql_quote(self._memory_limit)}")
            con.execute(f"PRAGMA threads={int(self._threads)}")
            con.execute("PRAGMA preserve_insertion_order=false")
            con.execute(SCHEMA_SQL)
            db_follows_rows = _scalar_int(con, "SELECT COUNT(*) FROM follows")
            db_posts_rows = _scalar_int(con, "SELECT COUNT(*) FROM posts")
            has_db_follows = db_follows_rows > 0
            has_db_posts = db_posts_rows > 0
            if self.shards_dir is not None:
                follows_dir = self.shards_dir / "follows"
                posts_dir = self.shards_dir / "posts"
                follows_seq, follows_shard_files, follows_shard_rows = _scan_parquet_dir(follows_dir)
                posts_seq, posts_shard_files, posts_shard_rows = _scan_parquet_dir(posts_dir)
        except BaseException as exc:
            self._init_error = exc
            self._ready.set()
            return

        def refresh_views() -> None:
            assert con is not None
            if follows_dir is not None and follows_shard_files > 0:
                glob_expr = _sql_quote(str((follows_dir / "*.parquet").resolve()))
                if has_db_follows:
                    con.execute(
                        f"CREATE OR REPLACE TEMP VIEW v_follows AS "
                        f"SELECT follower_did, followee_did, source, collected_at FROM follows "
                        f"UNION ALL "
                        f"SELECT follower_did, followee_did, source, collected_at FROM read_parquet({glob_expr})"
                    )
                else:
                    con.execute(
                        f"CREATE OR REPLACE TEMP VIEW v_follows AS "
                        f"SELECT follower_did, followee_did, source, collected_at FROM read_parquet({glob_expr})"
                    )
            else:
                con.execute(
                    "CREATE OR REPLACE TEMP VIEW v_follows AS "
                    "SELECT follower_did, followee_did, source, collected_at FROM follows"
                )

            if posts_dir is not None and posts_shard_files > 0:
                p_glob = _sql_quote(str((posts_dir / "*.parquet").resolve()))
                if has_db_posts:
                    con.execute(
                        f"CREATE OR REPLACE TEMP VIEW v_posts AS "
                        f"SELECT * FROM posts UNION ALL SELECT * FROM read_parquet({p_glob})"
                    )
                else:
                    con.execute(
                        f"CREATE OR REPLACE TEMP VIEW v_posts AS SELECT * FROM read_parquet({p_glob})"
                    )
            else:
                con.execute("CREATE OR REPLACE TEMP VIEW v_posts AS SELECT * FROM posts")

        refresh_views()
        self._ready.set()

        buf_meta: dict[str, tuple[Any, ...]] = {}
        buf_accounts: dict[str, tuple[Any, ...]] = {}
        buf_follows: dict[tuple[str, str], tuple[Any, ...]] = {}
        buf_posts: dict[str, tuple[Any, ...]] = {}
        buf_state: dict[tuple[str, str], tuple[Any, ...]] = {}
        last_flush = time.monotonic()
        last_shard_flush = time.monotonic()

        def flush(*, force_shards: bool = False) -> None:
            nonlocal last_flush, last_shard_flush
            nonlocal follows_seq, posts_seq, follows_shard_files, posts_shard_files
            nonlocal follows_shard_rows, posts_shard_rows, db_follows_rows, db_posts_rows
            assert con is not None

            now = time.monotonic()
            sharded = self.shards_dir is not None

            if not sharded:
                if not (buf_meta or buf_accounts or buf_follows or buf_posts or buf_state):
                    last_flush = now
                    return
                con.begin()
                try:
                    _flush_meta_accounts(con, buf_meta, buf_accounts)
                    if buf_follows:
                        tbl = _rows_to_arrow(list(buf_follows.values()), _SCHEMA_FOLLOWS)
                        con.register("_b_follows", tbl)
                        con.execute(
                            """
                            INSERT INTO follows (follower_did, followee_did, source, collected_at)
                            SELECT follower_did, followee_did, source, collected_at FROM _b_follows
                            ON CONFLICT (follower_did, followee_did) DO NOTHING
                            """
                        )
                        con.unregister("_b_follows")
                        buf_follows.clear()
                    if buf_posts:
                        tbl = _rows_to_arrow(list(buf_posts.values()), _SCHEMA_POSTS)
                        con.register("_b_posts", tbl)
                        con.execute(
                            """
                            INSERT INTO posts (
                                uri, cid, author_did, created_at, indexed_at,
                                text, langs, reply_root_uri, reply_parent_uri, quote_uri,
                                has_media, embed_type, alt_texts, mention_dids, tags,
                                like_count, repost_count, reply_count, quote_count,
                                collected_at
                            )
                            SELECT * FROM _b_posts
                            ON CONFLICT (uri) DO UPDATE SET
                                like_count = EXCLUDED.like_count,
                                repost_count = EXCLUDED.repost_count,
                                reply_count = EXCLUDED.reply_count,
                                quote_count = EXCLUDED.quote_count,
                                collected_at = EXCLUDED.collected_at
                            """
                        )
                        con.unregister("_b_posts")
                        buf_posts.clear()
                    _flush_state(con, buf_state)
                    con.commit()
                except BaseException:
                    con.rollback()
                    raise
                last_flush = time.monotonic()
                return

            should_flush_shards = force_shards or (
                len(buf_follows) >= self._shard_follows_rows
                or len(buf_posts) >= self._shard_posts_rows
                or (
                    bool(buf_follows or buf_posts or buf_state)
                    and (now - last_shard_flush) >= self._shard_flush_interval
                )
            )

            need_view_refresh = False
            if should_flush_shards:
                if buf_follows:
                    assert follows_dir is not None
                    tbl = _rows_to_arrow(list(buf_follows.values()), _SCHEMA_FOLLOWS)
                    _write_parquet_atomic(follows_dir, follows_seq, tbl)
                    follows_seq += 1
                    was_empty = follows_shard_files == 0
                    follows_shard_files += 1
                    follows_shard_rows += tbl.num_rows
                    buf_follows.clear()
                    if was_empty:
                        need_view_refresh = True
                if buf_posts:
                    assert posts_dir is not None
                    tbl = _rows_to_arrow(list(buf_posts.values()), _SCHEMA_POSTS)
                    _write_parquet_atomic(posts_dir, posts_seq, tbl)
                    posts_seq += 1
                    was_empty = posts_shard_files == 0
                    posts_shard_files += 1
                    posts_shard_rows += tbl.num_rows
                    buf_posts.clear()
                    if was_empty:
                        need_view_refresh = True

            commit_state = should_flush_shards and bool(buf_state)
            commit_meta_acct = bool(buf_meta or buf_accounts) and (
                force_shards
                or should_flush_shards
                or (len(buf_meta) + len(buf_accounts)) >= self._batch_size
                or (now - last_flush) >= self._flush_interval
            )
            if commit_meta_acct or commit_state:
                con.begin()
                try:
                    if commit_meta_acct:
                        _flush_meta_accounts(con, buf_meta, buf_accounts)
                    if commit_state:
                        _flush_state(con, buf_state)
                    con.commit()
                except BaseException:
                    con.rollback()
                    raise
                last_flush = time.monotonic()

            if should_flush_shards:
                last_shard_flush = time.monotonic()
            if need_view_refresh:
                refresh_views()

        try:
            while True:
                now = time.monotonic()
                timeout = max(0.05, self._flush_interval - (now - last_flush))
                if self.shards_dir is not None:
                    timeout = min(timeout, max(0.05, self._shard_flush_interval - (now - last_shard_flush)))
                try:
                    item = self._queue.get(timeout=timeout)
                except queue.Empty:
                    flush(force_shards=False)
                    continue

                if isinstance(item, _WriteOp):
                    if item.kind == "meta":
                        for row in item.rows:
                            buf_meta[row[0]] = row
                    elif item.kind == "accounts":
                        for row in item.rows:
                            buf_accounts[row[0]] = row
                    elif item.kind == "follows":
                        for row in item.rows:
                            buf_follows[(row[0], row[1])] = row
                    elif item.kind == "posts":
                        for row in item.rows:
                            buf_posts[row[0]] = row
                    elif item.kind == "state":
                        for row in item.rows:
                            buf_state[(row[0], row[1])] = row

                    if self.shards_dir is None:
                        total_buf = (
                            len(buf_meta)
                            + len(buf_accounts)
                            + len(buf_follows)
                            + len(buf_posts)
                            + len(buf_state)
                        )
                        if total_buf >= self._batch_size or (time.monotonic() - last_flush) >= self._flush_interval:
                            flush(force_shards=False)
                    else:
                        if (
                            len(buf_follows) >= self._shard_follows_rows
                            or len(buf_posts) >= self._shard_posts_rows
                            or (len(buf_meta) + len(buf_accounts)) >= self._batch_size
                            or (time.monotonic() - last_flush) >= self._flush_interval
                            or (time.monotonic() - last_shard_flush) >= self._shard_flush_interval
                        ):
                            flush(force_shards=False)
                else:
                    try:
                        flush(force_shards=True)
                        if item.kind == "flush":
                            item.future.set_result(None)
                        elif item.kind == "shard_counts":
                            if self.shards_dir is None:
                                assert con is not None
                                e_cnt = _scalar_int(con, "SELECT COUNT(*) FROM follows")
                                p_cnt = _scalar_int(con, "SELECT COUNT(*) FROM posts")
                            else:
                                e_cnt = db_follows_rows + follows_shard_rows
                                p_cnt = db_posts_rows + posts_shard_rows
                            item.future.set_result((e_cnt, p_cnt))
                        elif item.kind == "query":
                            assert con is not None and item.sql is not None
                            res = con.execute(item.sql, item.params or []).fetchall()
                            item.future.set_result(res)
                        elif item.kind == "execute":
                            assert con is not None and item.sql is not None
                            con.execute(item.sql, item.params or [])
                            item.future.set_result(None)
                        elif item.kind == "executemany":
                            assert con is not None and item.sql is not None
                            con.begin()
                            try:
                                con.executemany(item.sql, item.params or [])
                                con.commit()
                            except BaseException:
                                con.rollback()
                                raise
                            item.future.set_result(None)
                        elif item.kind == "close":
                            item.future.set_result(None)
                            break
                    except BaseException as exc:
                        item.future.set_exception(exc)
                        if item.kind == "close":
                            break
        finally:
            if con is not None:
                try:
                    flush(force_shards=True)
                finally:
                    con.close()

    def enqueue_meta(self, mapping: dict[str, Any]) -> None:
        rows = [
            (k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
            for k, v in mapping.items()
        ]
        if rows:
            self._queue.put(_WriteOp("meta", rows))

    def enqueue_accounts(self, rows: list[tuple[Any, ...]]) -> None:
        if rows:
            self._queue.put(_WriteOp("accounts", rows))

    def enqueue_follows(self, rows: list[tuple[Any, ...]]) -> None:
        if rows:
            self._queue.put(_WriteOp("follows", rows))

    def enqueue_posts(self, rows: list[tuple[Any, ...]]) -> None:
        if rows:
            self._queue.put(_WriteOp("posts", rows))

    def enqueue_state(self, rows: list[tuple[Any, ...]]) -> None:
        if rows:
            self._queue.put(_WriteOp("state", rows))

    async def flush(self) -> None:
        fut: Future[None] = Future()
        self._queue.put(_ControlOp("flush", fut))
        await asyncio.wrap_future(fut)

    async def fast_row_counts(self) -> tuple[int, int]:
        """Return (follows_rows, posts_rows) using Parquet metadata in sharded mode."""
        fut: Future[tuple[int, int]] = Future()
        self._queue.put(_ControlOp("shard_counts", fut))
        return await asyncio.wrap_future(fut)

    async def query(self, sql: str, params: Sequence[Any] | None = None) -> list[tuple[Any, ...]]:
        fut: Future[list[tuple[Any, ...]]] = Future()
        self._queue.put(_ControlOp("query", fut, sql=sql, params=params))
        return await asyncio.wrap_future(fut)

    async def execute(self, sql: str, params: Sequence[Any] | None = None) -> None:
        fut: Future[None] = Future()
        self._queue.put(_ControlOp("execute", fut, sql=sql, params=params))
        await asyncio.wrap_future(fut)

    async def executemany(self, sql: str, params_seq: Sequence[Sequence[Any]]) -> None:
        if not params_seq:
            return
        fut: Future[None] = Future()
        self._queue.put(_ControlOp("executemany", fut, sql=sql, params=params_seq))
        await asyncio.wrap_future(fut)

    async def close(self) -> None:
        fut: Future[None] = Future()
        self._queue.put(_ControlOp("close", fut))
        await asyncio.wrap_future(fut)
        self._thread.join(timeout=30)


def _flush_meta_accounts(
    con: duckdb.DuckDBPyConnection,
    buf_meta: dict[str, tuple[Any, ...]],
    buf_accounts: dict[str, tuple[Any, ...]],
) -> None:
    if buf_meta:
        tbl = _rows_to_arrow(list(buf_meta.values()), _SCHEMA_META)
        con.register("_b_meta", tbl)
        con.execute(
            """
            INSERT INTO crawl_meta (key, value)
            SELECT key, value FROM _b_meta
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
            """
        )
        con.unregister("_b_meta")
        buf_meta.clear()
    if buf_accounts:
        tbl = _rows_to_arrow(list(buf_accounts.values()), _SCHEMA_ACCOUNTS)
        con.register("_b_accounts", tbl)
        con.execute(
            """
            INSERT INTO accounts (
                did, handle, display_name, description,
                followers_count, follows_count, posts_count,
                created_at, indexed_at, labels,
                is_core, hop, discovery_score,
                fetch_status, profile_fetched_at
            )
            SELECT * FROM _b_accounts
            ON CONFLICT (did) DO UPDATE SET
                handle = COALESCE(EXCLUDED.handle, accounts.handle),
                display_name = COALESCE(EXCLUDED.display_name, accounts.display_name),
                description = COALESCE(EXCLUDED.description, accounts.description),
                followers_count = COALESCE(EXCLUDED.followers_count, accounts.followers_count),
                follows_count = COALESCE(EXCLUDED.follows_count, accounts.follows_count),
                posts_count = COALESCE(EXCLUDED.posts_count, accounts.posts_count),
                created_at = COALESCE(EXCLUDED.created_at, accounts.created_at),
                indexed_at = COALESCE(EXCLUDED.indexed_at, accounts.indexed_at),
                labels = COALESCE(EXCLUDED.labels, accounts.labels),
                is_core = accounts.is_core OR EXCLUDED.is_core,
                hop = COALESCE(accounts.hop, EXCLUDED.hop),
                discovery_score = COALESCE(EXCLUDED.discovery_score, accounts.discovery_score),
                fetch_status = COALESCE(EXCLUDED.fetch_status, accounts.fetch_status),
                profile_fetched_at = COALESCE(EXCLUDED.profile_fetched_at, accounts.profile_fetched_at)
            """
        )
        con.unregister("_b_accounts")
        buf_accounts.clear()


def _flush_state(
    con: duckdb.DuckDBPyConnection,
    buf_state: dict[tuple[str, str], tuple[Any, ...]],
) -> None:
    if buf_state:
        tbl = _rows_to_arrow(list(buf_state.values()), _SCHEMA_STATE)
        con.register("_b_state", tbl)
        con.execute(
            """
            INSERT INTO crawl_state (
                did, task_type, status, cursor,
                pages_fetched, items_fetched, last_error, updated_at
            )
            SELECT * FROM _b_state
            ON CONFLICT (did, task_type) DO UPDATE SET
                status = EXCLUDED.status,
                cursor = EXCLUDED.cursor,
                pages_fetched = EXCLUDED.pages_fetched,
                items_fetched = EXCLUDED.items_fetched,
                last_error = EXCLUDED.last_error,
                updated_at = EXCLUDED.updated_at
            """
        )
        con.unregister("_b_state")
        buf_state.clear()


def init_sharded_workspace(
    source_db: Path,
    target_db: Path,
    shards_dir: Path,
    *,
    memory_limit: str = "10GB",
    threads: int = 8,
) -> dict[str, Any]:
    source_db = Path(source_db)
    target_db = Path(target_db)
    shards_dir = Path(shards_dir)
    if not source_db.exists():
        raise FileNotFoundError(f"Source DB not found: {source_db}")
    if target_db.exists():
        raise FileExistsError(f"Refusing to overwrite existing target DB: {target_db}")
    follows_dir = shards_dir / "follows"
    posts_dir = shards_dir / "posts"
    for d in (follows_dir, posts_dir):
        if d.exists() and any(d.glob("*.parquet")):
            raise FileExistsError(f"Refusing to overwrite non-empty shard directory: {d}")

    target_db.parent.mkdir(parents=True, exist_ok=True)
    follows_dir.mkdir(parents=True, exist_ok=True)
    posts_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.monotonic()
    con = duckdb.connect(str(target_db))
    try:
        con.execute(f"PRAGMA memory_limit={_sql_quote(memory_limit)}")
        con.execute(f"PRAGMA threads={int(threads)}")
        con.execute("PRAGMA preserve_insertion_order=false")
        con.execute(SCHEMA_SQL)
        con.execute(f"ATTACH {_sql_quote(str(source_db.resolve()))} AS src (READ_ONLY)")
        con.execute("INSERT INTO crawl_meta SELECT * FROM src.crawl_meta")
        con.execute("INSERT INTO accounts SELECT * FROM src.accounts")
        con.execute("INSERT INTO crawl_state SELECT * FROM src.crawl_state")

        follows_cnt = _scalar_int(con, "SELECT COUNT(*) FROM src.follows")
        if follows_cnt > 0:
            con.execute(
                f"COPY (SELECT follower_did, followee_did, source, collected_at FROM src.follows) "
                f"TO {_sql_quote(str(follows_dir.resolve()))} "
                f"(FORMAT PARQUET, COMPRESSION ZSTD, FILE_SIZE_BYTES '32MB', FILENAME_PATTERN 'base_{{i}}')"
            )
        posts_cnt = _scalar_int(con, "SELECT COUNT(*) FROM src.posts")
        if posts_cnt > 0:
            con.execute(
                f"COPY (SELECT * FROM src.posts) "
                f"TO {_sql_quote(str(posts_dir.resolve()))} "
                f"(FORMAT PARQUET, COMPRESSION ZSTD, FILE_SIZE_BYTES '64MB', FILENAME_PATTERN 'base_{{i}}')"
            )
        accounts_cnt = _scalar_int(con, "SELECT COUNT(*) FROM accounts")
        core_cnt = _scalar_int(con, "SELECT COUNT(*) FROM accounts WHERE is_core")
        con.execute("DETACH src")
        con.execute("CHECKPOINT")
    finally:
        con.close()

    return {
        "source_db": str(source_db),
        "target_db": str(target_db),
        "shards_dir": str(shards_dir),
        "core_accounts": core_cnt,
        "total_accounts": accounts_cnt,
        "exported_follows": follows_cnt,
        "exported_posts": posts_cnt,
        "elapsed_seconds": round(time.monotonic() - t0, 2),
    }


def compact_sharded_workspace(
    work_db: Path,
    shards_dir: Path,
    output_db: Path,
    *,
    memory_limit: str = "12GB",
    threads: int = 8,
) -> dict[str, Any]:
    work_db = Path(work_db)
    shards_dir = Path(shards_dir)
    output_db = Path(output_db)
    if not work_db.exists():
        raise FileNotFoundError(f"Work DB not found: {work_db}")
    if output_db.exists():
        raise FileExistsError(f"Refusing to overwrite existing output DB: {output_db}")

    output_db.parent.mkdir(parents=True, exist_ok=True)
    spill_dir = output_db.parent / f".{output_db.stem}.duckdb_tmp"
    spill_dir.mkdir(parents=True, exist_ok=True)

    follows_dir = shards_dir / "follows"
    posts_dir = shards_dir / "posts"
    has_f_parquet = follows_dir.exists() and any(follows_dir.glob("*.parquet"))
    has_p_parquet = posts_dir.exists() and any(posts_dir.glob("*.parquet"))

    t0 = time.monotonic()
    con = duckdb.connect(str(output_db))
    try:
        con.execute(f"PRAGMA memory_limit={_sql_quote(memory_limit)}")
        con.execute(f"PRAGMA threads={int(threads)}")
        con.execute("PRAGMA preserve_insertion_order=false")
        con.execute(f"PRAGMA temp_directory={_sql_quote(str(spill_dir.resolve()))}")
        con.execute(f"ATTACH {_sql_quote(str(work_db.resolve()))} AS work (READ_ONLY)")

        con.execute("CREATE TABLE crawl_meta AS SELECT * FROM work.crawl_meta")
        con.execute("CREATE TABLE accounts AS SELECT * FROM work.accounts")
        con.execute("CREATE TABLE crawl_state AS SELECT * FROM work.crawl_state")

        f_sources = ["SELECT follower_did, followee_did, source, collected_at FROM work.follows"]
        if has_f_parquet:
            f_glob = _sql_quote(str((follows_dir / "*.parquet").resolve()))
            f_sources.append(f"SELECT follower_did, followee_did, source, collected_at FROM read_parquet({f_glob})")
        f_union = " UNION ALL ".join(f_sources)
        con.execute(
            f"""
            CREATE TABLE follows AS
            SELECT
                follower_did,
                followee_did,
                arg_min(source, collected_at) AS source,
                min(collected_at) AS collected_at
            FROM ({f_union})
            GROUP BY follower_did, followee_did
            ORDER BY follower_did, followee_did
            """
        )

        p_sources = ["SELECT * FROM work.posts"]
        if has_p_parquet:
            p_glob = _sql_quote(str((posts_dir / "*.parquet").resolve()))
            p_sources.append(f"SELECT * FROM read_parquet({p_glob})")
        p_union = " UNION ALL ".join(p_sources)
        con.execute(
            f"""
            CREATE TABLE posts AS
            SELECT * EXCLUDE (_rn)
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY uri ORDER BY collected_at DESC) AS _rn
                FROM ({p_union})
            )
            WHERE _rn = 1
            ORDER BY author_did, created_at
            """
        )

        core_cnt = _scalar_int(con, "SELECT COUNT(*) FROM accounts WHERE is_core")
        edges_cnt = _scalar_int(con, "SELECT COUNT(*) FROM follows")
        posts_cnt = _scalar_int(con, "SELECT COUNT(*) FROM posts")
        con.execute("DETACH work")
        con.execute("CHECKPOINT")
    finally:
        con.close()
        try:
            for p in spill_dir.glob("*"):
                p.unlink(missing_ok=True)
            spill_dir.rmdir()
        except OSError:
            pass

    return {
        "work_db": str(work_db),
        "shards_dir": str(shards_dir),
        "output_db": str(output_db),
        "output_bytes": output_db.stat().st_size if output_db.exists() else 0,
        "core_accounts": core_cnt,
        "dedup_follows": edges_cnt,
        "dedup_posts": posts_cnt,
        "elapsed_seconds": round(time.monotonic() - t0, 2),
    }
