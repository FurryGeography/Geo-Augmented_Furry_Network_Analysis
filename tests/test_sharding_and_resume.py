from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import duckdb

import furry_geography_lab.collector as collector_mod
from furry_geography_lab.collector import CrawlConfig, run_experiment
from furry_geography_lab.db import (
    SCHEMA_SQL,
    compact_sharded_workspace,
    init_sharded_workspace,
)
from furry_geography_lab.monitor import ProgressMonitor


class _FakeBskyServer:
    def __init__(self, *, reject_cursor: str | None = None) -> None:
        self.reject_cursor = reject_cursor
        self.calls: list[tuple[str, dict[str, list[str]]]] = []
        self._lock = threading.Lock()

        now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
        self.follows_pages: dict[str, list[tuple[list[str], str | None]]] = {
            "did:a": [
                (["did:x1", "did:x2"], "c_f1"),
                (["did:x3", "did:x4"], "c_f2"),
                (["did:x5"], "c_f3"),
                (["did:x6"], None),
            ],
            "did:b": [
                (["did:x1"], "b_f1"),
                (["did:x2"], None),
            ],
        }
        self.posts_pages: dict[str, list[tuple[list[dict], str | None]]] = {
            "did:a": [
                ([self._make_feed_item("did:a", "p1", now - timedelta(days=1))], "2026-11-18T00:00:00Z"),
                ([self._make_feed_item("did:a", "p2", now - timedelta(days=20))], "2026-10-30T00:00:00Z"),
                ([self._make_feed_item("did:a", "p3", now - timedelta(days=120))], "2026-07-20T00:00:00Z"),
                ([self._make_feed_item("did:a", "p4", now - timedelta(days=200))], None),
            ],
            "did:b": [
                ([self._make_feed_item("did:b", "b1", now - timedelta(days=5))], "2026-11-10T00:00:00Z"),
                ([self._make_feed_item("did:b", "b2", now - timedelta(days=40))], None),
            ],
        }

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                with outer._lock:
                    outer.calls.append((parsed.path, qs))

                if parsed.path.endswith("/app.bsky.actor.getProfiles"):
                    actors = qs.get("actors", [])
                    profiles: list[dict[str, object]] = [
                        {
                            "did": d,
                            "handle": f"{d.replace(':', '_')}.bsky.social",
                            "displayName": d,
                            "description": "furry test",
                            "followersCount": 50,
                            "followsCount": 400 if d == "did:a" else 100,
                            "postsCount": 400 if d == "did:a" else 100,
                            "createdAt": "2024-01-01T00:00:00Z",
                            "indexedAt": "2026-11-01T00:00:00Z",
                            "labels": [],
                        }
                        for d in actors
                    ]
                    self._send_json(200, {"profiles": profiles})
                    return

                actor = (qs.get("actor") or [""])[0]
                cursor = qs["cursor"][0] if qs.get("cursor") else None
                if outer.reject_cursor and cursor == outer.reject_cursor:
                    self._send_json(400, {"error": "InvalidCursor"})
                    return

                if parsed.path.endswith("/app.bsky.graph.getFollows"):
                    follow_pages = outer.follows_pages.get(actor, [])
                    idx = outer._page_index(follow_pages, cursor)
                    dids, next_cur = follow_pages[idx] if idx < len(follow_pages) else ([], None)
                    body: dict = {"follows": [{"did": d} for d in dids]}
                    if next_cur:
                        body["cursor"] = next_cur
                    self._send_json(200, body)
                    return

                if parsed.path.endswith("/app.bsky.feed.getAuthorFeed"):
                    post_pages = outer.posts_pages.get(actor, [])
                    idx = outer._page_index(post_pages, cursor)
                    feed, next_cur = post_pages[idx] if idx < len(post_pages) else ([], None)
                    body = {"feed": feed}
                    if next_cur:
                        body["cursor"] = next_cur
                    self._send_json(200, body)
                    return

                self._send_json(404, {})

            def _send_json(self, code: int, obj: dict) -> None:
                raw = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args) -> None:
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}/xrpc"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @staticmethod
    def _make_feed_item(did: str, rkey: str, created_at: datetime) -> dict:
        iso = created_at.isoformat().replace("+00:00", "Z")
        return {
            "post": {
                "uri": f"at://{did}/app.bsky.feed.post/{rkey}",
                "cid": f"cid_{rkey}",
                "author": {"did": did},
                "indexedAt": iso,
                "likeCount": 5,
                "repostCount": 1,
                "replyCount": 0,
                "quoteCount": 0,
                "record": {
                    "text": f"hello {rkey}",
                    "createdAt": iso,
                    "langs": ["en"],
                },
            }
        }

    @staticmethod
    def _page_index(pages: list[tuple[list, str | None]], cursor: str | None) -> int:
        if cursor is None:
            return 0
        for idx, (_, cur) in enumerate(pages):
            if cur == cursor:
                return idx + 1
        return len(pages)

    def __enter__(self) -> _FakeBskyServer:
        self._thread.start()
        return self

    def __exit__(self, *args) -> None:
        self._server.shutdown()
        self._server.server_close()


class ShardingAndResumeTest(unittest.IsolatedAsyncioTestCase):
    async def test_cursor_resume_sharding_epoch_rotation_and_compact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base_db = root / "base_200k.duckdb"
            work_db = root / "work_500k.duckdb"
            shards_dir = root / "shards_500k"
            compact_db = root / "compact_500k.duckdb"

            with _FakeBskyServer() as srv, mock.patch.object(collector_mod, "API_BASE", srv.base_url):
                # Phase 1: Initial truncated crawl into legacy DuckDB (cap 2 follows pages, 2 posts pages)
                cfg1 = CrawlConfig(
                    db_path=base_db,
                    seeds=("did:a", "did:b"),
                    target_accounts=2,
                    days=365,
                    max_follows_pages=2,
                    seed_followers_pages=0,
                    max_posts_pages=2,
                    max_concurrency=4,
                    max_rpm=6000,
                )
                res1 = await run_experiment(cfg1)
                self.assertEqual(res1["core_accounts"], 2)
                self.assertEqual(res1["total_edges"], 6)  # did:a (4 from 2 pages) + did:b (2 from 2 pages)
                self.assertEqual(res1["total_posts"], 4)  # did:a (2 from 2 pages) + did:b (2 from 2 pages)

                with duckdb.connect(str(base_db), read_only=True) as con:
                    st = dict(
                        con.execute(
                            "SELECT did || ':' || task_type, status FROM crawl_state"
                        ).fetchall()
                    )
                    self.assertEqual(st["did:a:follows"], "truncated")
                    self.assertEqual(st["did:b:follows"], "done")
                    self.assertEqual(st["did:a:posts"], "truncated")
                    self.assertEqual(st["did:b:posts"], "done")

                # Phase 2: Migrate base_db into tiny work_db + Parquet shards
                init_info = init_sharded_workspace(base_db, work_db, shards_dir)
                self.assertEqual(init_info["exported_follows"], 6)
                self.assertEqual(init_info["exported_posts"], 4)
                self.assertTrue(any((shards_dir / "follows").glob("*.parquet")))
                self.assertTrue(any((shards_dir / "posts").glob("*.parquet")))

                # Phase 3: Resume truncated tasks with unlimited budgets (-1) & tiny epoch budget (1 req/epoch)
                srv.calls.clear()
                cfg2 = CrawlConfig(
                    db_path=work_db,
                    shards_dir=shards_dir,
                    seeds=(),
                    target_accounts=2,
                    days=365,
                    max_follows_pages=-1,
                    seed_followers_pages=0,
                    max_posts_pages=-1,
                    resume_truncated=True,
                    epoch_request_budget=1,
                    window_size=2,
                    max_concurrency=4,
                    max_rpm=6000,
                )
                res2 = await run_experiment(cfg2)
                self.assertEqual(res2["total_edges"], 8)  # +2 remaining edges for did:a
                self.assertEqual(res2["total_posts"], 6)  # +2 remaining posts for did:a

                # Verify cursor resume NEVER re-fetched pages 1-2 for did:a or touched did:b!
                follows_calls = [qs for path, qs in srv.calls if path.endswith("getFollows")]
                posts_calls = [qs for path, qs in srv.calls if path.endswith("getAuthorFeed")]
                self.assertEqual([c.get("cursor") for c in follows_calls], [["c_f2"], ["c_f3"]])
                self.assertEqual([c.get("actor") for c in follows_calls], [["did:a"], ["did:a"]])
                self.assertEqual(
                    [c.get("cursor") for c in posts_calls],
                    [["2026-10-30T00:00:00Z"], ["2026-07-20T00:00:00Z"]],
                )

                # Shrinking budget from unlimited (-1) back to finite (4) must be rejected
                cfg_shrink = CrawlConfig(
                    db_path=work_db,
                    shards_dir=shards_dir,
                    seeds=(),
                    target_accounts=2,
                    days=365,
                    max_follows_pages=4,
                    max_posts_pages=-1,
                    resume_truncated=True,
                )
                with self.assertRaisesRegex(ValueError, "shrink"):
                    await run_experiment(cfg_shrink)

                # Phase 4: Compact sharded workspace into clean analytics DuckDB
                comp = compact_sharded_workspace(work_db, shards_dir, compact_db)
                self.assertEqual(comp["dedup_follows"], 8)
                self.assertEqual(comp["dedup_posts"], 6)
                with duckdb.connect(str(compact_db), read_only=True) as con:
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM follows").fetchone()[0], 8)
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 6)
                    self.assertEqual(
                        con.execute("SELECT status FROM crawl_state WHERE did='did:a' AND task_type='posts'").fetchone()[0],
                        "done",
                    )

                # Verify progress.json was written atomically
                progress_path = work_db.with_suffix(work_db.suffix + ".progress.json")
                self.assertTrue(progress_path.exists())
                snap = json.loads(progress_path.read_text(encoding="utf-8"))
                self.assertEqual(snap["status"], "completed")
                self.assertEqual(snap["total_edges"], 8)
                self.assertEqual(snap["total_posts"], 6)

    async def test_expired_cursor_falls_back_to_page_one(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db_path = root / "stale.duckdb"
            shards_dir = root / "shards"
            end = datetime(2026, 11, 25, 0, 0, tzinfo=timezone.utc)
            start = end - timedelta(days=365)

            with duckdb.connect(str(db_path)) as con:
                con.execute(SCHEMA_SQL)
                con.executemany(
                    "INSERT INTO crawl_meta VALUES (?, ?)",
                    [
                        ("started_at", end.isoformat()),
                        ("cutoff_at", start.isoformat()),
                        ("window_end_at", end.isoformat()),
                        ("days", "365"),
                        ("max_follows_pages", "2"),
                        ("max_posts_pages", "2"),
                    ],
                )
                con.execute(
                    "INSERT INTO accounts (did, is_core, hop, fetch_status, follows_count, posts_count, profile_fetched_at) "
                    "VALUES ('did:b', true, 0, 'ok', 100, 100, now())"
                )
                con.execute(
                    "INSERT INTO crawl_state VALUES ('did:b', 'follows', 'truncated', 'stale_cur', 1, 1, NULL, now())"
                )

            with _FakeBskyServer(reject_cursor="stale_cur") as srv, mock.patch.object(
                collector_mod, "API_BASE", srv.base_url
            ):
                cfg = CrawlConfig(
                    db_path=db_path,
                    shards_dir=shards_dir,
                    seeds=(),
                    target_accounts=1,
                    days=365,
                    max_follows_pages=-1,
                    max_posts_pages=-1,
                    resume_truncated=True,
                    skip_posts=True,
                    max_concurrency=2,
                    max_rpm=6000,
                )
                res = await run_experiment(cfg)
                self.assertEqual(res["total_edges"], 2)
                follows_calls = [qs.get("cursor") for path, qs in srv.calls if path.endswith("getFollows")]
                self.assertEqual(follows_calls, [["stale_cur"], None, ["b_f1"]])

    def test_live_web_monitor_endpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db_path = root / "mon.duckdb"
            mon = ProgressMonitor(db_path, target_accounts=500_000, status_host="127.0.0.1", status_port=0)
            import socket

            blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            blocker.bind(("127.0.0.1", 0))
            blocker.listen(1)
            occupied_port = blocker.getsockname()[1]
            mon.status_port = occupied_port
            try:
                mon.start()
                self.assertIsNotNone(mon.url)
                self.assertNotEqual(mon.url, f"http://127.0.0.1:{occupied_port}")
                mon.set_stage(
                    "Stage 1: Follows",
                    detail="500k",
                    stage_done=10,
                    stage_total=1000,
                    stage_pages_est=100,
                    reset_stage_timer=True,
                )
                for _ in range(25):
                    mon.record_request(status_code=200, latency_ms=420.0)
                mon.add_session_counts(edges=500, follows_pages=25)

                with urllib.request.urlopen(f"{mon.url}/") as r:
                    html = r.read().decode("utf-8")
                    self.assertEqual(r.status, 200)
                    self.assertIn("Furry Geography Lab", html)

                with urllib.request.urlopen(f"{mon.url}/api/progress") as r:
                    payload = json.loads(r.read().decode("utf-8"))
                    self.assertEqual(r.status, 200)
                    self.assertEqual(payload["status"], "running")
                    self.assertEqual(payload["requests_total"], 25)
                    self.assertEqual(payload["stage_pages_done"], 25)
                    self.assertEqual(payload["stage_pages_est"], 100)
                    self.assertIsNotNone(payload["eta_seconds"])
            finally:
                mon.stop(final_status="completed")
                blocker.close()
            self.assertTrue(mon.progress_file.exists())
            saved = json.loads(mon.progress_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "completed")
