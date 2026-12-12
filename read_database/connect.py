import os, tempfile, duckdb

from setting.mytype import PATHS, WINDOW
from .constant import MEMORY_LIMIT, THREADS

def connectDatabase(
    dbPath: PATHS,
    memoryLimit: str = MEMORY_LIMIT,
    threads: int = THREADS
) -> duckdb.DuckDBPyConnection:
    """
    Read-only connection to the crawler database.
    DuckDB spills to the local temp folder instead of OneDrive.
    """
    tempDir = os.path.join(tempfile.gettempdir(), "fur_duckdb_tmp")
    os.makedirs(tempDir, exist_ok=True)

    con = duckdb.connect(
        str(dbPath),
        read_only=True,
        config={
            "memory_limit": memoryLimit,
            "threads": threads,
            "temp_directory": tempDir
        }
    )
    con.sql("SET enable_progress_bar = false")

    return con

def getPostsWindow(dbPath: PATHS) -> WINDOW:
    """
    Observation window of the posts crawl: (crawl_meta.cutoff_at, crawl_meta.window_end_at).
    """
    con = connectDatabase(dbPath)
    meta = dict(
        con.sql(
            "SELECT key, value FROM crawl_meta WHERE key IN ('cutoff_at', 'window_end_at')"
        ).fetchall()
    )
    con.close()

    return meta["cutoff_at"][:10], meta["window_end_at"][:10]
