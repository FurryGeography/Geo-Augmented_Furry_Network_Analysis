import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import duckdb

from furry_geography_lab.collector import CrawlConfig, run_experiment
from furry_geography_lab.db import SCHEMA_SQL


class ContinuationTest(unittest.IsolatedAsyncioTestCase):
    async def test_expand_beyond_wave_twenty_without_moving_post_window(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.duckdb'
            end = datetime.fromisoformat('2026-11-26T18:31:02+00:00')
            start = end - timedelta(days=365)
            with duckdb.connect(str(path)) as con:
                con.execute(SCHEMA_SQL)
                con.executemany('INSERT INTO crawl_meta VALUES (?, ?)', [
                    ('started_at', end.isoformat()), ('cutoff_at', start.isoformat()),
                    ('days', '365'), ('max_follows_pages', '0'), ('max_posts_pages', '4'),
                    ('finished_at', end.isoformat()),
                ])
                con.execute("""INSERT INTO accounts (did, is_core, hop, fetch_status, follows_count, profile_fetched_at)
                    VALUES ('a', true, 20, 'ok', 1, now()), ('b', true, 20, 'ok', 1, now()),
                           ('c', true, 20, 'ok', 1, now()), ('d', false, NULL, 'ok', 1, now())""")
                con.execute("INSERT INTO follows SELECT did, 'd', 'follows', now() FROM accounts WHERE is_core")
            config = CrawlConfig(db_path=path, seeds=(), target_accounts=4, max_follows_pages=0,
                                 max_posts_pages=4, skip_posts=True)
            result = await run_experiment(config)
            self.assertEqual(result['core_accounts'], 4)
            with duckdb.connect(str(path), read_only=True) as con:
                meta = dict(con.execute('SELECT key, value FROM crawl_meta').fetchall())
                self.assertEqual((meta['cutoff_at'], meta['window_end_at']), (start.isoformat(), end.isoformat()))
                self.assertEqual(con.execute("SELECT hop FROM accounts WHERE did='d'").fetchall(), [(21,)])
            config.max_posts_pages = 5
            with self.assertRaisesRegex(ValueError, 'max_posts_pages'):
                await run_experiment(config)
            with duckdb.connect(str(path), read_only=True) as con:
                self.assertEqual(dict(con.execute('SELECT key, value FROM crawl_meta').fetchall()), meta)
