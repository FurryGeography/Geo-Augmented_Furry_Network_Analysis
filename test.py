import os

DATA_ROOT = r"C:\Users\tengd\OneDrive - University of Tennessee\Fur Research\Data"
DB = os.path.join(DATA_ROOT, "furry_500k_final.duckdb")

import duckdb

conn = duckdb.connect(DB, read_only=True)

df = conn.sql("""
SELECT 'accounts' AS table_name, COUNT(*) AS n FROM accounts
UNION ALL
SELECT 'follows', COUNT(*) FROM follows
UNION ALL
SELECT 'posts', COUNT(*) FROM posts;
""").df()
print(df.to_string(index=False))

df = conn.sql("""
SELECT
    is_core,
    hop,
    fetch_status,
    COUNT(*) AS n
FROM accounts
GROUP BY 1, 2, 3
ORDER BY n DESC;
""").df()
print(df.to_string(index=False))

df = conn.sql("""
SELECT
    source,
    COUNT(*) AS n
FROM follows
GROUP BY source
ORDER BY n DESC;
""").df()
print(df.to_string(index=False))

df = conn.sql("""
SELECT
    task_type,
    status,
    COUNT(*) AS n_accounts,
    SUM(items_fetched) AS n_items
FROM crawl_state
GROUP BY 1, 2
ORDER BY 1, 2;
""").df()
print(df.to_string(index=False))

df = conn.sql("""
SELECT
    MIN(created_at) AS first_post,
    MAX(created_at) AS last_post,
    COUNT(DISTINCT author_did) AS authors
FROM posts;
""").df()

print(df.to_string(index=False))