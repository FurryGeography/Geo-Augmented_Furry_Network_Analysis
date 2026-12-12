---
name: bsky-user-lookup
description: >-
  Query a Bluesky user in the local furry-geography DuckDB databases by profile URL,
  DID, or handle, returning profile metadata, crawl state, authored posts, mentions/interactions,
  and follow-graph neighborhood analysis. Use when the user provides a Bluesky ID/handle/DID/URL
  and asks whether the user is in the database or asks for all stored information about that user.
---

# Bluesky User Lookup

Query a Bluesky account across the local read-only DuckDB snapshots in this workspace (`accounts`, `crawl_state`, `posts`, `follows`, and `crawl_meta`) and present a structured Chinese summary.

## Supported Inputs

Accept any of the following identifiers directly:
- Bluesky profile URL, e.g. `https://bsky.app/profile/furrybsky.photocat.blue` or `https://bsky.app/profile/did:plc:...`
- DID, e.g. `did:plc:aupuhq2jwb3ld6mhyn55hhha`
- Handle (with or without `@`, or short prefix without `.bsky.social`)

## Safety & Database Selection

- Always query completed DuckDB files in **read-only** mode. Never open an actively written database (any `.duckdb` that has a sibling `.wal` file, such as `data/furry_500k.duckdb` during crawling).
- By default, [lookup_user.py](./scripts/lookup_user.py) selects the first available completed database in order:
  1. `data/furry_500k_final.duckdb`
  2. `data/furry_200k.duckdb`
  3. `data/furry_50k.duckdb`
  4. `data/furry_lab.duckdb`
- If the user specifies a dataset (e.g., "查 200k 库" or "查 50k 库"), pass `--db data/furry_200k.duckdb` (or the requested path).

## Steps

1. Run the lookup script from the workspace root:

   ```sh
   .venv/bin/python .agents/skills/bsky-user-lookup/scripts/lookup_user.py "<identifier>"
   ```

   Optional flags:
   - `--db <path>`: target a specific completed DuckDB file.
   - `--list-edges <incoming|outgoing|mutual|all>`: also export full follower / followee / mutual account lists when requested by the user.
   - `--skip-text-scan`: skip the `posts.text` handle substring scan if a faster lookup is needed.

2. Check `found_in_accounts` and `found_anywhere` in the JSON output:
   - If `found_in_accounts` is `false` and `fuzzy_matches` is non-empty, report that no exact match exists and list the candidate fuzzy matches for the user to confirm.
   - If a DID was supplied and `found_in_accounts` is `false` while `found_anywhere` is `true`, explain that the DID has no profile row in `accounts` yet, and summarize whatever `follows` / `posts` references were found.

3. Present the results concisely in Markdown with clickable `file://` links to the queried DuckDB file(s), organized into four sections:
   - **开头结论**：明确说明在所查库中是否存在、是否为核心样本（`is_core`、`hop`）、是否早在 `furry_50k.duckdb` 就已入样（如 `in_50k_db` 非空），以及主要信息集中在哪些维度。
   - **1. 账号档案（`accounts` 表）**：抓取时间、DID、Handle、昵称、简介、注册/索引时间、全站粉丝/关注/贴文计数快照、`labels`、`is_core`、`hop`、`discovery_score`、`fetch_status`。
   - **2. 采集状态（`crawl_state` 表）**：`follows` 与 `posts` 任务的 `status`、`pages_fetched`、`items_fetched`，说明是否触及翻页上限（`truncated`）或存在 `last_error`。
   - **3. 贴文与互动（`posts` 表）**：
     - 本人贴文：实收条数、对照 `crawl_meta` 观察窗口说明（近 1 年作者贴文，含回复与引用、不含转发；若为 0 条但档案 `posts_count > 0` 且任务 `done`，说明窗口内无公开本人贴文）。若有贴文，补充时间跨度、原创/回复/引用/带媒体数量、赞/转/评/引汇总与中位数、主要语言、高频标签，以及代表性高赞/近期贴文预览。
     - 他人互动与提及：`@mention`、直接回复、同帖回复、引用、正文 handle 提及数量与独立作者数；若有互动，列出主要互动账号（`top_interactors`）。
   - **4. 关注网络（`follows` 表）**：
     - 出边（关注数、有档案目标数、`is_core` 数、按 `hop` 分布）
     - 入边（圈内被关注数、占全站粉丝比、`is_core` 数、按 `hop` 分布）
     - 双向互关数（占观测入边比、占圈内出边比）
     - 邻域特征：互关/入边/出边近邻的主要语言分布，以及若干高粉丝代表账号（优先展示互关或圈内关注者）。
