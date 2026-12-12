import marimo

__generated_with = "0.26.0"
app = marimo.App(width="full", app_title="Furry Geography Lab — Bluesky Dashboard")


@app.cell
def _():
    import re
    from pathlib import Path

    import altair as alt
    import duckdb
    import marimo as mo
    import polars as pl

    return Path, alt, duckdb, mo, pl, re


@app.cell
def _(Path, mo):
    default_db = next(
        (p for p in ("data/furry_500k_final.duckdb", "data/furry_200k.duckdb", "data/furry_50k.duckdb", "data/furry_lab.duckdb") if Path(p).exists()),
        "data/furry_500k_final.duckdb",
    )
    db_path_input = mo.ui.text(
        value=default_db,
        label="DuckDB 数据库路径",
        full_width=True,
    )
    mo.vstack(
        [
            mo.md("# Furry Geography Lab — Bluesky 实验数据看板"),
            db_path_input,
        ]
    )
    return (db_path_input,)


@app.cell
def _(Path, db_path_input, duckdb, mo, pl):
    db_file = Path(db_path_input.value)
    mo.stop(
        not db_file.exists(),
        mo.callout(f"未找到数据库文件：`{db_file}`。请先运行 `uv run furry-geography-lab`。", kind="warn"),
    )
    try:
        con = duckdb.connect(str(db_file), read_only=True)
        con.execute("SET threads=4")
    except duckdb.IOException as exc:
        mo.stop(
            True,
            mo.callout(
                f"无法打开 `{db_file}`（可能正被后台采集任务持有 DuckDB 写锁）：`{exc}`。请等待采集完成，或切换至其他只读库。",
                kind="warn",
            ),
        )

    def query_pl(sql: str, params=None, registers=None):
        with con.cursor() as cur:
            for name, tbl in (registers or {}).items():
                cur.register(name, tbl)
            return pl.from_arrow(cur.sql(sql, params=params).to_arrow_table())

    primary_lang_df = query_pl(
        """
        SELECT author_did AS did, lang
        FROM (
            SELECT
                author_did,
                lower(split_part(lang, '-', 1)) AS lang,
                ROW_NUMBER() OVER (PARTITION BY author_did ORDER BY COUNT(*) DESC, lower(split_part(lang, '-', 1))) AS rn
            FROM posts, UNNEST(langs) AS t(lang)
            WHERE len(langs) > 0 AND lang IS NOT NULL AND lang != ''
            GROUP BY 1, 2
        )
        WHERE rn = 1
        """
    )

    return con, db_file, primary_lang_df, query_pl


@app.cell
def _(con, graph_nodes_df, mo):
    with con.cursor() as _cur:
        meta_rows = dict(_cur.execute("SELECT key, value FROM crawl_meta").fetchall())
        summary = _cur.execute(
            """
            WITH authors AS (
                SELECT author_did AS did, count(*) AS n FROM posts GROUP BY author_did
            )
            SELECT count(*) AS core_n, count(p.did) AS posters, coalesce(sum(p.n), 0) AS posts,
                   count(*) FILTER (WHERE f.status = 'truncated') AS capped_follows,
                   count(*) FILTER (WHERE s.status = 'truncated') AS capped_authors,
                   coalesce(sum(p.n) FILTER (WHERE s.status = 'truncated'), 0) AS capped_posts,
                   count(*) FILTER (WHERE s.status = 'failed') AS failed,
                   count(*) FILTER (WHERE s.status = 'in_progress') AS in_progress
            FROM accounts a
            LEFT JOIN authors p ON p.did = a.did
            LEFT JOIN crawl_state s ON s.did = a.did AND s.task_type = 'posts'
            LEFT JOIN crawl_state f ON f.did = a.did AND f.task_type = 'follows'
            WHERE a.is_core
            """
        ).fetchall()[0]

    core_n, active_posters, total_posts, capped_follows, capped_authors, capped_posts, failed, in_progress = summary
    internal_edges = graph_nodes_df["internal_in"].sum()
    mutual_edges = graph_nodes_df["mutual_cnt"].sum()
    _cutoff = meta_rows.get("cutoff_at", "—")[:10]

    stats = mo.hstack(
        [
            mo.stat(label="滚雪球样本", value=f"{core_n:,}", caption="按关注关系入样，不等于身份认证"),
            mo.stat(label="观测到的圈内关注边", value=f"{internal_edges:,}", caption=f"{capped_follows:,} 个关注列表触及页数上限"),
            mo.stat(label="观测边中的互关占比", value=f"{mutual_edges / internal_edges:.1%}" if internal_edges else "—", caption=f"{mutual_edges // 2:,} 对双向关注"),
            mo.stat(label="观测到发帖的账号", value=f"{active_posters:,}", caption=f"占核心样本 {active_posters / core_n:.1%}" if core_n else "无核心账号"),
            mo.stat(label="实收作者贴文", value=f"{total_posts:,}", caption=f"自 {_cutoff} 起；含回复和引用，不含转发"),
        ],
        widths="equal",
        gap=1,
    )
    _share = f"{capped_posts / total_posts:.1%}" if total_posts else "—"
    _incomplete = f"{failed:,} 失败" + (f"、{in_progress:,} 未结束" if in_progress else "")
    mo.vstack([mo.md("## 1. 实验总览"), stats, mo.md(
        f"**帖子覆盖：** {capped_authors:,} 个账号触及翻页上限，却贡献了实收帖子的 **{_share}**；"
        f"帖子任务 {_incomplete}。没有采到帖子不等于没有发帖。"
    )])
    return


@app.cell
def _(alt, mo, query_pl):
    cohort_month_df = query_pl(
        """
        WITH active AS (SELECT DISTINCT author_did AS did FROM posts)
        SELECT
            date_trunc('month', a.created_at) AS month,
            CASE WHEN act.did IS NOT NULL THEN '有观测贴文' ELSE '未观测到贴文' END AS activity,
            COUNT(*) AS accounts
        FROM accounts a
        LEFT JOIN active act ON act.did = a.did
        WHERE a.is_core AND a.created_at IS NOT NULL
        GROUP BY 1, 2
        ORDER BY 1
        """
    )

    cohort_ret_df = query_pl(
        """
        WITH p AS (SELECT author_did AS did, COUNT(*) AS cnt FROM posts GROUP BY 1)
        SELECT
            CASE
                WHEN a.created_at < TIMESTAMPTZ '2024-01-01' THEN '2023 及以前'
                WHEN a.created_at < TIMESTAMPTZ '2024-10-01' THEN '2024-01 至 09'
                WHEN a.created_at < TIMESTAMPTZ '2024-12-01' THEN '2024-10 至 11'
                WHEN a.created_at < TIMESTAMPTZ '2026-01-01' THEN '2024-12 至 2025'
                ELSE '2026 及以后'
            END AS cohort,
            COUNT(*) AS accounts,
            COUNT(*) FILTER (WHERE COALESCE(p.cnt, 0) > 0) AS active_1y,
            ROUND(100.0 * COUNT(*) FILTER (WHERE COALESCE(p.cnt, 0) > 0) / COUNT(*), 1) AS active_pct,
            ROUND(MEDIAN(COALESCE(a.followers_count, 0)), 0) AS median_followers
        FROM accounts a
        LEFT JOIN p ON p.did = a.did
        WHERE a.is_core AND a.created_at IS NOT NULL
        GROUP BY 1
        ORDER BY 1
        """
    )

    seg_df = query_pl(
        """
        WITH p AS (SELECT author_did AS did, COUNT(*) AS yr_posts FROM posts GROUP BY 1)
        SELECT
            CASE
                WHEN COALESCE(p.yr_posts, 0) = 0 THEN '0. 未观测到贴文'
                WHEN p.yr_posts < 10 THEN '1. 1–9 条'
                WHEN p.yr_posts < 100 THEN '2. 10–99 条'
                WHEN p.yr_posts < 300 THEN '3. 100–299 条'
                ELSE '4. 至少 300 条'
            END AS segment,
            COUNT(*) AS accounts,
            ROUND(MEDIAN(COALESCE(a.followers_count, 0)), 0) AS median_followers,
            ROUND(AVG(COALESCE(p.yr_posts, 0)), 1) AS avg_yr_posts
        FROM accounts a
        LEFT JOIN p ON p.did = a.did
        WHERE a.is_core
        GROUP BY 1
        ORDER BY 1
        """
    )

    hop_drift_df = query_pl(
        """
        WITH active AS (SELECT DISTINCT author_did AS did FROM posts)
        SELECT
            hop,
            COUNT(*) AS accounts,
            ROUND(100.0 * COUNT(act.did) / COUNT(*), 1) AS active_pct,
            ROUND(
                100.0 * COUNT(*) FILTER (
                    WHERE regexp_matches(
                        lower(coalesce(a.description, '')),
                        '(furry|fursuit|fursona|anthro|kemono|ケモノ|兽|福瑞|furs|paw|fox|wolf|dragon)'
                    )
                ) / COUNT(*),
                1
            ) AS bio_keyword_pct
        FROM accounts a
        LEFT JOIN active act ON act.did = a.did
        WHERE a.is_core AND a.hop IS NOT NULL
        GROUP BY hop
        ORDER BY hop
        """
    )
    cohort_chart = (
        alt.Chart(cohort_month_df)
        .mark_bar()
        .encode(
            x=alt.X("month:T", title="账号注册月份"),
            y=alt.Y("accounts:Q", title="核心账号数"),
            color=alt.Color(
                "activity:N",
                title="近一年状态",
                scale=alt.Scale(domain=["有观测贴文", "未观测到贴文"], range=["#2563eb", "#94a3b8"]),
            ),
            tooltip=["month:T", "activity", "accounts"],
        )
        .properties(title="按注册月份分组：窗口内是否采到贴文", height=260)
    )

    seg_chart = (
        alt.Chart(seg_df)
        .mark_bar()
        .encode(
            x=alt.X("segment:N", title="每账号实收贴数（触顶时为下限）", sort="ascending"),
            y=alt.Y("accounts:Q", title="账号数"),
            color=alt.Color("median_followers:Q", title="中位粉丝数", scale=alt.Scale(scheme="tealblues")),
            tooltip=["segment", "accounts", "median_followers", "avg_yr_posts"],
        )
        .properties(title="样本发帖量分布（颜色 = 中位粉丝数）", height=260)
    )

    _hop_drift_long = hop_drift_df.unpivot(
        index=["hop", "accounts"],
        on=["bio_keyword_pct", "active_pct"],
        variable_name="metric",
        value_name="pct",
    )
    hop_drift_chart = (
        alt.Chart(_hop_drift_long)
        .mark_line(point=True)
        .encode(
            x=alt.X("hop:O", title="滚雪球 Hop（0=种子，越靠右越外围）"),
            y=alt.Y("pct:Q", title="占比 (%)"),
            color=alt.Color(
                "metric:N",
                title="指标",
                scale=alt.Scale(
                    domain=["bio_keyword_pct", "active_pct"],
                    range=["#dc2626", "#2563eb"],
                ),
            ),
            tooltip=["hop", "accounts", "metric", "pct"],
        )
        .properties(title="扩圈边界漂移：简介含兽圈/兽设词占比 (bio_keyword_pct) 与窗口内有贴占比 (active_pct)", height=240)
    )

    mo.vstack(
        [
            mo.md("## 2. 注册批次、观测发帖量与扩圈漂移"),
            mo.hstack([mo.ui.altair_chart(cohort_chart), mo.ui.altair_chart(seg_chart)], widths="equal"),
            mo.ui.altair_chart(hop_drift_chart),
            mo.ui.table(cohort_ret_df, selection=None),
        ]
    )
    return


@app.cell
def _(alt, con, mo, pl, primary_lang_df, query_pl, re):
    _regs = {"primary_lang": primary_lang_df}

    # Account-level primary language (reuses single precomputed primary_lang_df)
    acct_lang_df = query_pl(
        """
        SELECT
            lang,
            COUNT(*) AS authors,
            ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS author_pct
        FROM primary_lang
        GROUP BY 1
        ORDER BY authors DESC
        LIMIT 12
        """,
        registers=_regs,
    )

    # Row-normalized cross-language follow matrix (% of follower_lang's outgoing follows)
    cross_lang_df = query_pl(
        """
        WITH top_langs AS (
            SELECT lang FROM primary_lang GROUP BY lang HAVING COUNT(*) >= 3 ORDER BY COUNT(*) DESC LIMIT 8
        ),
        pairs AS (
            SELECT
                p1.lang AS follower_lang,
                p2.lang AS followee_lang,
                COUNT(*) AS edges
            FROM follows f
            JOIN primary_lang p1 ON p1.did = f.follower_did
            JOIN primary_lang p2 ON p2.did = f.followee_did
            WHERE p1.lang IN (SELECT lang FROM top_langs)
              AND p2.lang IN (SELECT lang FROM top_langs)
            GROUP BY 1, 2
        )
        SELECT
            follower_lang,
            followee_lang,
            edges,
            ROUND(100.0 * edges / SUM(edges) OVER (PARTITION BY follower_lang), 1) AS row_pct
        FROM pairs
        """,
        registers=_regs,
    )

    # Row-normalized UTC hourly timezone fingerprint across dynamic top-6 primary languages + other
    hour_norm_df = query_pl(
        """
        WITH top6 AS (
            SELECT lang FROM primary_lang GROUP BY lang ORDER BY COUNT(*) DESC LIMIT 6
        ),
        raw AS (
            SELECT
                EXTRACT(HOUR FROM timezone('UTC', p.created_at))::INT AS utc_hour,
                CASE WHEN pl.lang IN (SELECT lang FROM top6) THEN pl.lang ELSE 'other' END AS lang_group,
                COUNT(*) AS posts
            FROM posts p
            JOIN primary_lang pl ON pl.did = p.author_did
            WHERE p.created_at IS NOT NULL
            GROUP BY 1, 2
        )
        SELECT
            utc_hour,
            lang_group,
            posts,
            ROUND(100.0 * posts / SUM(posts) OVER (PARTITION BY lang_group), 2) AS hour_pct
        FROM raw
        ORDER BY utc_hour
        """,
        registers=_regs,
    )

    # Extract region flags & furcon mentions from core account bios/display_names
    with con.cursor() as _cur:
        bio_rows = _cur.execute(
            "SELECT COALESCE(display_name, '') || ' ' || COALESCE(description, '') FROM accounts WHERE is_core"
        ).fetchall()

    flag_re = re.compile(r"[\U0001F1E6-\U0001F1FF]{2}")
    furcon_patterns = {
        "Anthrocon": re.compile(r"\b(anthrocon|ac20\d\d)\b", re.I),
        "MFF (Midwest FurFest)": re.compile(r"\b(midwest\s*furfest|mff\s*2?\d*)\b", re.I),
        "FWA (Furry Weekend Atlanta)": re.compile(r"\b(furry\s*weekend|fwa\s*2?\d*)\b", re.I),
        "Eurofurence": re.compile(r"\b(eurofurence|ef\s*2?\d)\b", re.I),
        "Infurnity (以撒/台湾)": re.compile(r"\b(infurnity)\b", re.I),
        "JMoF (日本)": re.compile(r"\b(jmof)\b", re.I),
        "Confuzzled (UK)": re.compile(r"\b(confuzzled|cfz)\b", re.I),
        "BLFC": re.compile(r"\b(blfc)\b", re.I),
        "FC (Further Confusion)": re.compile(r"\b(further\s*confusion)\b", re.I),
        "NordicFuzzCon": re.compile(r"\b(nordicfuzzcon|nfc\s*2?\d*)\b", re.I),
    }

    flag_counts: dict[str, int] = {}
    flag_acct_total = 0
    con_counts: dict[str, int] = {}
    for (text,) in bio_rows:
        found_flags = set(flag_re.findall(text))
        if found_flags:
            flag_acct_total += 1
            for fl in found_flags:
                code = "".join(chr(ord(c) - 0x1F1E6 + ord("A")) for c in fl)
                label = f"{fl} {code}"
                flag_counts[label] = flag_counts.get(label, 0) + 1
        for cname, pat in furcon_patterns.items():
            if pat.search(text):
                con_counts[cname] = con_counts.get(cname, 0) + 1

    flag_df = (
        pl.DataFrame({"region_flag": list(flag_counts.keys()), "accounts": list(flag_counts.values())})
        .sort("accounts", descending=True)
        .head(12)
        if flag_counts
        else pl.DataFrame({"region_flag": [], "accounts": []})
    )
    con_df = (
        pl.DataFrame({"furcon": list(con_counts.keys()), "accounts": list(con_counts.values())})
        .sort("accounts", descending=True)
        if con_counts
        else pl.DataFrame({"furcon": [], "accounts": []})
    )

    acct_lang_chart = (
        alt.Chart(acct_lang_df)
        .mark_bar()
        .encode(
            y=alt.Y("lang:N", sort="-x", title="主语区代码"),
            x=alt.X("authors:Q", title="活跃账号数（按人计）"),
            tooltip=["lang", "authors", "author_pct"],
        )
        .properties(title="活跃账号主语区分布（按人头，消除高频号偏斜）", height=270)
    )

    cross_base = alt.Chart(cross_lang_df).encode(
        x=alt.X("followee_lang:N", title="被关注者主语区"),
        y=alt.Y("follower_lang:N", title="关注者主语区"),
    )
    cross_chart = (
        (
            cross_base.mark_rect().encode(
                color=alt.Color("row_pct:Q", scale=alt.Scale(scheme="blues", domain=[0, 100]), title="行占比 %"),
                tooltip=["follower_lang", "followee_lang", "row_pct", "edges"],
            )
            + cross_base.mark_text(fontSize=11).encode(
                text=alt.Text("row_pct:Q", format=".0f"),
                color=alt.condition(alt.datum.row_pct > 55, alt.value("white"), alt.value("#1e293b")),
            )
        )
        .properties(title="关注去向占比（仅在双方语言均入选的观测边中计算）", height=270)
    )

    hour_chart = (
        alt.Chart(hour_norm_df)
        .mark_line(point=True)
        .encode(
            x=alt.X("utc_hour:O", title="UTC 小时 (0-23)"),
            y=alt.Y("hour_pct:Q", title="该语区全天发帖占比 (%)"),
            color=alt.Color("lang_group:N", title="主语区"),
            tooltip=["utc_hour", "lang_group", "hour_pct", "posts"],
        )
        .properties(title="归一化 UTC 时区作息指纹（消除语区体量差异）", height=270)
    )

    flag_cov_pct = flag_acct_total / max(len(bio_rows), 1) * 100.0
    flag_chart = (
        alt.Chart(flag_df)
        .mark_bar()
        .encode(
            y=alt.Y("region_flag:N", sort="-x", title="国旗 Emoji"),
            x=alt.X("accounts:Q", title="账号数"),
            tooltip=["region_flag", "accounts"],
        )
        .properties(title=f"Bio 国旗信号（仅 {flag_acct_total} 人/{flag_cov_pct:.1f}% 填写，存在地区习惯偏斜）", height=250)
    )
    con_chart = (
        alt.Chart(con_df)
        .mark_bar()
        .encode(
            y=alt.Y("furcon:N", sort="-x", title="兽展提及"),
            x=alt.X("accounts:Q", title="账号数"),
            tooltip=["furcon", "accounts"],
        )
        .properties(title="Bio 兽展（Furcon）地理锚点提及", height=250)
    )

    mo.vstack(
        [
            mo.md("## 3. 发帖语言与 UTC 时段\n\n语言标签、简介中的旗帜和兽展名称不是居住地。"),
            mo.hstack([mo.ui.altair_chart(acct_lang_chart), mo.ui.altair_chart(cross_chart)], widths="equal"),
            mo.ui.altair_chart(hour_chart),
            mo.hstack(
                [
                    mo.ui.altair_chart(flag_chart) if len(flag_df) > 0 else mo.md("_暂无国旗信号_"),
                    mo.ui.altair_chart(con_chart) if len(con_df) > 0 else mo.md("_暂无兽展 Bio 提及_"),
                ],
                widths="equal",
            ),
        ]
    )
    return


@app.cell
def _(alt, mo, pl, query_pl):
    graph_nodes_df = query_pl(
        """
        WITH core AS MATERIALIZED (
            SELECT did, ROW_NUMBER() OVER () AS node_id FROM accounts WHERE is_core
        ),
        edges AS MATERIALIZED (
            SELECT c1.node_id AS src, c2.node_id AS dst FROM follows f
            JOIN core c1 ON c1.did = f.follower_did
            JOIN core c2 ON c2.did = f.followee_did
        ),
        in_deg AS (
            SELECT dst AS node_id, COUNT(*) AS internal_in FROM edges GROUP BY dst
        ),
        out_deg AS (
            SELECT src AS node_id, COUNT(*) AS internal_out FROM edges GROUP BY src
        ),
        mut AS (
            SELECT e.src AS node_id, COUNT(*) AS mutual_cnt FROM edges e
            JOIN edges r ON r.src = e.dst AND r.dst = e.src
            GROUP BY e.src
        ),
        mention_rows AS (
            SELECT p.author_did, UNNEST(p.mention_dids) AS m_did
            FROM posts p JOIN core authors ON authors.did = p.author_did
            WHERE len(p.mention_dids) > 0
        ),
        mentions_in AS (
            SELECT m_did AS did, COUNT(*) AS mentioned_by_core FROM mention_rows
            WHERE m_did IN (SELECT did FROM core) AND author_did != m_did
            GROUP BY 1
        )
        SELECT
            a.handle,
            a.display_name,
            COALESCE(i.internal_in, 0) AS internal_in,
            COALESCE(o.internal_out, 0) AS internal_out,
            COALESCE(m.mutual_cnt, 0) AS mutual_cnt,
            ROUND(100.0 * COALESCE(m.mutual_cnt, 0) / NULLIF(i.internal_in, 0), 1) AS followed_back_pct,
            COALESCE(mi.mentioned_by_core, 0) AS observed_core_mentions,
            a.followers_count AS global_followers,
            ROUND(100.0 * COALESCE(i.internal_in, 0) / NULLIF(a.followers_count, 0), 2) AS core_concentration_pct,
            a.hop
        FROM core c JOIN accounts a ON a.did = c.did
        LEFT JOIN in_deg i ON i.node_id = c.node_id
        LEFT JOIN out_deg o ON o.node_id = c.node_id
        LEFT JOIN mut m ON m.node_id = c.node_id
        LEFT JOIN mentions_in mi ON mi.did = c.did
        ORDER BY internal_in DESC, mutual_cnt DESC, c.did
        """
    )

    external_hubs_df = query_pl(
        """
        WITH core AS (SELECT did FROM accounts WHERE is_core),
        top_external AS (
            SELECT f.followee_did, COUNT(*) AS followed_by_core
            FROM follows f JOIN core c ON c.did = f.follower_did
            WHERE f.followee_did NOT IN (SELECT did FROM core)
            GROUP BY f.followee_did ORDER BY followed_by_core DESC, f.followee_did LIMIT 30
        )
        SELECT
            COALESCE(a.handle, e.followee_did) AS handle,
            a.display_name,
            e.followed_by_core,
            a.followers_count AS global_followers,
            ROUND(100.0 * e.followed_by_core / NULLIF((SELECT COUNT(*) FROM core), 0), 2) AS pct_of_core
        FROM top_external e LEFT JOIN accounts a ON a.did = e.followee_did
        ORDER BY e.followed_by_core DESC, e.followee_did
        """
    )

    _max_out = int(graph_nodes_df["internal_out"].max() or 0)
    _out_cuts = [0, 9, 24, 49, 99, 199, 299, 399] + ([500] if _max_out > 500 else [])
    _out_labels = ["0", "1–9", "10–24", "25–49", "50–99", "100–199", "200–299", "300–399", "400–500"] + (
        ["500+"] if _max_out > 500 else []
    )
    _in_cuts = [0, 9, 24, 49, 99, 199, 299, 499, 999, 2499, 4999]
    _in_labels = [
        "0", "1–9", "10–24", "25–49", "50–99", "100–199",
        "200–299", "300–499", "500–999", "1000–2499", "2500–4999", "5000+",
    ]
    _density = graph_nodes_df.group_by(
        pl.col("internal_out").bin_intervals(_out_cuts, labels=_out_labels, right_closed=True).cast(pl.String).alias("out_bin"),
        pl.col("internal_in").bin_intervals(_in_cuts, labels=_in_labels, right_closed=True).cast(pl.String).alias("in_bin"),
    ).len(name="accounts")
    assert _density["accounts"].sum() == graph_nodes_df.height
    _heatmap = (
        alt.Chart(_density)
        .mark_rect()
        .encode(
            x=alt.X("out_bin:O", title="观测出度（关注圈内账号数，受翻页上限约束）", scale=alt.Scale(domain=_out_labels)),
            y=alt.Y("in_bin:O", title="观测入度（被圈内账号关注数）", scale=alt.Scale(domain=_in_labels[::-1])),
            color=alt.Color("accounts:Q", title="账号数（对数色阶）", scale=alt.Scale(type="log", scheme="viridis")),
            tooltip=[alt.Tooltip("out_bin:O", title="出度"), alt.Tooltip("in_bin:O", title="入度"),
                     alt.Tooltip("accounts:Q", title="核心账号数", format=",d")],
        )
        .properties(title=f"全部 {graph_nodes_df.height:,} 个核心账号的圈内关注关系", height=320)
    )

    mo.vstack(
        [
            mo.md("## 4. 社交图谱核心结构与互动枢纽"),
            mo.ui.altair_chart(_heatmap),
            mo.md(
                "每个账号只计入一格；空白格表示没有账号落入该档。零度表示未采到相应方向的边，"
                "不等于实际没有。关注列表和帖子均有翻页上限，以下排名基于观测值。"
                "回关率（`followed_back_pct`）= 互关数 / 观测入度；圈内粉丝占比"
                "（`core_concentration_pct`）以资料快照的全站粉丝数为分母。分母为零或缺失时留空。"
            ),
            mo.ui.tabs(
                {
                    "圈内核心枢纽 Top 30（按观测入度）": mo.ui.table(
                        graph_nodes_df.filter(pl.col("internal_in") > 0).head(30), selection=None
                    ),
                    "圈内提及枢纽 Top 30（按采到的非自我 @ 次数）": mo.ui.table(
                        graph_nodes_df.filter(pl.col("observed_core_mentions") > 0)
                        .sort("observed_core_mentions", descending=True, maintain_order=True).head(30),
                        selection=None,
                    ),
                    "外部节点 Top 30（按关注它的核心账号数）": mo.ui.table(external_hubs_df, selection=None),
                }
            ),
        ]
    )
    return (graph_nodes_df,)


@app.cell
def _(alt, mo, query_pl):
    # Separate untruncated (status='done') from truncated accounts so the recent-month truncation spike is never misread as organic growth
    weekly_df = query_pl(
        """
        WITH st AS (SELECT did, status FROM crawl_state WHERE task_type = 'posts')
        SELECT
            date_trunc('week', p.created_at) AS week,
            COUNT(*) AS all_posts,
            COUNT(*) FILTER (WHERE st.status = 'done') AS untruncated_posts,
            COUNT(DISTINCT p.author_did) AS active_authors
        FROM posts p
        JOIN st ON st.did = p.author_did
        WHERE p.created_at IS NOT NULL
        GROUP BY 1
        ORDER BY 1
        """
    )

    post_kind_df = query_pl(
        """
        SELECT
            CASE
                WHEN reply_parent_uri IS NOT NULL THEN 'reply (回复)'
                WHEN quote_uri IS NOT NULL THEN 'quote (引用)'
                ELSE 'original (原创主贴)'
            END AS post_kind,
            COUNT(*) AS posts,
            ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS share_pct,
            ROUND(MEDIAN(like_count), 1) AS median_likes,
            ROUND(AVG(like_count), 1) AS mean_likes
        FROM posts
        GROUP BY 1
        ORDER BY posts DESC
        """
    )

    embed_df = query_pl(
        """
        WITH counts AS (
            SELECT COALESCE(embed_type, 'none (纯文本)') AS raw_type, COUNT(*) AS cnt
            FROM posts GROUP BY 1
        ),
        tot AS (SELECT SUM(cnt) AS n FROM counts),
        keep AS (SELECT raw_type FROM counts, tot WHERE cnt >= GREATEST(10, n * 0.001))
        SELECT
            CASE
                WHEN COALESCE(embed_type, 'none (纯文本)') IN (SELECT raw_type FROM keep)
                THEN COALESCE(embed_type, 'none (纯文本)')
                ELSE 'other (其他)'
            END AS embed_type,
            COUNT(*) AS posts,
            ROUND(MEDIAN(like_count), 1) AS median_likes,
            ROUND(AVG(like_count), 1) AS mean_likes
        FROM posts
        GROUP BY 1
        ORDER BY posts DESC
        """
    )

    tags_df = query_pl(
        """
        SELECT
            tag,
            COUNT(*) AS uses,
            COUNT(DISTINCT author_did) AS authors
        FROM posts, UNNEST(tags) AS t(tag)
        WHERE len(tags) > 0 AND tag IS NOT NULL AND tag != ''
        GROUP BY 1
        ORDER BY authors DESC, uses DESC
        LIMIT 25
        """
    )

    weekly_long = weekly_df.unpivot(
        index=["week", "active_authors"],
        on=["untruncated_posts", "all_posts"],
        variable_name="series",
        value_name="posts",
    )

    trend_posts_chart = (
        alt.Chart(weekly_long)
        .mark_line()
        .encode(
            x=alt.X("week:T", title="周"),
            y=alt.Y("posts:Q", title="周贴文数"),
            color=alt.Color(
                "series:N",
                title="口径",
                scale=alt.Scale(
                    domain=["untruncated_posts", "all_posts"],
                    range=["#2563eb", "#cbd5e1"],
                ),
            ),
            tooltip=["week:T", "series", "posts", "active_authors"],
        )
        .properties(title="周发帖量：未截断账号 vs 全样本（近期更易被采到）", height=250)
    )

    trend_authors_chart = (
        alt.Chart(weekly_df)
        .mark_area(opacity=0.45, line=True, color="#0f766e")
        .encode(
            x=alt.X("week:T", title="周"),
            y=alt.Y("active_authors:Q", title="周活跃发帖账号数"),
            tooltip=["week:T", "active_authors", "untruncated_posts"],
        )
        .properties(title="每周观测到的独立作者数", height=250)
    )

    embed_chart = (
        alt.Chart(embed_df)
        .mark_bar()
        .encode(
            y=alt.Y("embed_type:N", sort="-x", title="内容形态"),
            x=alt.X("median_likes:Q", title="中位数点赞 (Median Likes)"),
            color=alt.Color("posts:Q", title="贴文数", scale=alt.Scale(scheme="blues")),
            tooltip=["embed_type", "posts", "median_likes", "mean_likes"],
        )
        .properties(title="不同内容形态的互动中位数（排除爆款均值干扰）", height=260)
    )

    tags_chart = (
        alt.Chart(tags_df)
        .mark_bar()
        .encode(
            y=alt.Y("tag:N", sort="-x", title="Hashtag"),
            x=alt.X("authors:Q", title="使用过的独立账号数（防单人刷屏）"),
            color=alt.Color("uses:Q", title="总使用次数", scale=alt.Scale(scheme="purples")),
            tooltip=["tag", "authors", "uses"],
        )
        .properties(title="社区共识 Hashtag Top 25（按覆盖独立作者数排序）", height=320)
    )

    mo.vstack(
        [
            mo.md("## 5. 时间趋势、内容互动与话题标签\n\n未截断账号是一个子样本，不代表全样本的无偏趋势；首尾周可能不足七天。"),
            mo.hstack([mo.ui.altair_chart(trend_posts_chart), mo.ui.altair_chart(trend_authors_chart)], widths="equal"),
            mo.hstack([mo.ui.altair_chart(embed_chart), mo.ui.table(post_kind_df, selection=None)], widths="equal"),
            mo.ui.altair_chart(tags_chart),
        ]
    )
    return


@app.cell
def _(mo):
    wf_lang = mo.ui.dropdown(
        options=["ALL", "en", "ja", "zh", "es", "de", "fr", "pt"],
        value="ALL",
        label="词频语区过滤",
    )
    wf_rank_by = mo.ui.dropdown(
        options={"按独立账号数（防刷屏）": "accounts", "按总出现次数": "uses"},
        value="按独立账号数（防刷屏）",
        label="排序口径",
    )
    wf_top_n = mo.ui.slider(start=15, stop=50, step=5, value=25, label="展示 Top N")
    mo.vstack(
        [
            mo.md("## 6. 词频分析（账号简介 Bio & 独立主贴正文）"),
            mo.hstack([wf_lang, wf_rank_by, wf_top_n]),
        ]
    )
    return wf_lang, wf_rank_by, wf_top_n


@app.cell
def _(alt, con, mo, pl, primary_lang_df, query_pl, wf_lang, wf_rank_by, wf_top_n):
    # Compact multilingual stopwords + web/contraction noise (shortcut: regex tokenization, no external NLP dict)
    _stopwords = (
        "the", "and", "for", "that", "this", "with", "you", "your", "have", "from", "just", "like",
        "are", "was", "not", "but", "all", "can", "out", "get", "one", "what", "when", "they", "their",
        "them", "there", "been", "more", "some", "will", "would", "about", "into", "than", "then",
        "also", "really", "very", "much", "here", "going", "know", "think", "want", "make", "time",
        "good", "see", "way", "how", "who", "why", "now", "too", "its", "our", "her", "his", "she",
        "him", "has", "had", "did", "dont", "cant", "wont", "isnt", "arent", "ive", "youre", "thats",
        "doesnt", "didnt", "wasnt", "werent", "havent", "hasnt", "hadnt", "wouldnt", "couldnt", "shouldnt", "aint",
        "https", "http", "www", "com", "net", "org", "bsky", "social", "amp", "still", "got", "being",
        "back", "even", "after", "first", "well", "look", "right", "take", "come", "made", "doing",
        "over", "only", "where", "which", "because", "could", "should", "always", "never", "every",
        "many", "thing", "things", "people", "something", "someone", "anything", "nothing", "everyone",
        "anyone", "everything", "though", "through", "around", "before", "while", "again", "already",
        "almost", "maybe", "probably", "actually", "pretty", "quite", "rather", "getting", "making",
        "trying", "looking", "feeling", "having", "saying", "thank", "thanks", "please", "sorry",
        "yeah", "yes", "nah", "these", "those", "any", "off", "gonna", "wanna", "let", "need", "put",
        "new", "old", "big", "little", "lot", "bit", "use", "may", "other", "most", "own", "same",
        "que", "para", "con", "por", "una", "los", "las", "del", "como", "pero", "mas", "más", "est",
        "son", "todo", "esta", "está", "les", "des", "pas", "pour", "dans", "avec", "sur", "plus",
        "und", "der", "die", "das", "ich", "nicht", "mit", "ein", "eine", "ist", "auch", "noch",
        "可以", "一下", "自己", "我的", "了一", "真的", "什么", "就是", "不是", "一个", "没有", "知道",
        "还是", "现在", "因为", "所以", "但是", "如果", "感觉", "觉得", "应该", "这样", "这么", "那个",
        "这个", "然后", "其实", "可能", "已经", "开始", "时候", "东西", "喜欢", "有点", "今天", "大家",
    )
    _sw_df = pl.DataFrame({"w": list(_stopwords)})
    _regs = {"primary_lang": primary_lang_df, "_sw": _sw_df}
    _lang = wf_lang.value
    _rank = wf_rank_by.value
    _top_n = int(wf_top_n.value)
    _order = "accounts DESC, uses DESC" if _rank == "accounts" else "uses DESC, accounts DESC"

    _clean_expr = """
        regexp_replace(
            regexp_replace(
                regexp_replace(
                    lower(raw_text),
                    '(https?://\\S+|www\\.\\S+|@[\\w.-]+|[a-z0-9-]+\\.(com|net|org|io|co|gg|tv|me|gay|social|bsky|carrd|linktr|ee)\\b)',
                    ' ',
                    'g'
                ),
                '[''’]s\\b',
                '',
                'g'
            ),
            '[''’]',
            '',
            'g'
        )
    """
    if _lang == "zh":
        # shortcut: CJK 2-char bigrams without external dictionary segmenter; favors two-character terms
        _tok_cte = """
            toks AS (
                SELECT id, substring(run, i, 2) AS w
                FROM (SELECT id, unnest(regexp_extract_all(txt, '[一-龥]{2,}')) AS run FROM clean),
                     generate_series(1, length(run) - 1) AS t(i)
                UNION ALL
                SELECT id, unnest(regexp_extract_all(txt, '[a-z]{3,}')) AS w
                FROM clean
            )
        """
    else:
        _tok_cte = """
            toks AS (
                SELECT id, unnest(regexp_extract_all(txt, '[a-zà-öø-ÿ]{3,}|[ァ-ヶー]{2,}|[一-龥]{2,4}')) AS w
                FROM clean
            )
        """

    _bio_join = "JOIN primary_lang pl ON pl.did = a.did AND pl.lang = ?" if _lang != "ALL" else ""
    _bio_params = [_lang] if _lang != "ALL" else []
    bio_wf_df = query_pl(
        f"""
        WITH src AS (
            SELECT a.did AS id, a.description AS raw_text
            FROM accounts a
            {_bio_join}
            WHERE a.is_core AND a.description IS NOT NULL AND a.description != ''
        ),
        clean AS (SELECT id, {_clean_expr} AS txt FROM src),
        {_tok_cte}
        SELECT t.w AS word, COUNT(DISTINCT t.id) AS accounts, COUNT(*) AS uses
        FROM toks t
        ANTI JOIN _sw ON _sw.w = t.w
        GROUP BY 1
        ORDER BY {_order}
        LIMIT {_top_n}
        """,
        params=_bio_params,
        registers=_regs,
    )

    with con.cursor() as _cur:
        _total_posts = _cur.execute("SELECT COUNT(*) FROM posts").fetchall()[0][0]
    _use_sample = _lang in ("ALL", "en") and _total_posts > 1_000_000
    _sample_cond = "AND hash(p.uri) % 10 = 0" if _use_sample else ""
    _post_lang_cond = (
        "AND list_contains(list_transform(p.langs, lambda x: lower(split_part(x, '-', 1))), ?)"
        if _lang != "ALL"
        else ""
    )
    _post_params = [_lang] if _lang != "ALL" else []
    post_wf_df = query_pl(
        f"""
        WITH src AS (
            SELECT p.author_did AS id, p.text AS raw_text
            FROM posts p
            WHERE p.reply_parent_uri IS NULL AND p.quote_uri IS NULL
              AND p.text IS NOT NULL AND p.text != ''
              {_post_lang_cond}
              {_sample_cond}
        ),
        clean AS (SELECT id, {_clean_expr} AS txt FROM src),
        {_tok_cte}
        SELECT t.w AS word, COUNT(DISTINCT t.id) AS accounts, COUNT(*) AS uses
        FROM toks t
        ANTI JOIN _sw ON _sw.w = t.w
        GROUP BY 1
        ORDER BY {_order}
        LIMIT {_top_n}
        """,
        params=_post_params,
        registers=_regs,
    )

    _x_field = "accounts:Q" if _rank == "accounts" else "uses:Q"
    _x_title = "覆盖独立账号数" if _rank == "accounts" else "总出现次数"
    _color_field = "uses:Q" if _rank == "accounts" else "accounts:Q"
    _color_title = "总出现次数" if _rank == "accounts" else "覆盖独立账号数"
    _scope_note = "10% 确定性抽样" if _use_sample else "全量独立主贴"

    bio_wf_chart = (
        alt.Chart(bio_wf_df)
        .mark_bar()
        .encode(
            y=alt.Y("word:N", sort="-x", title="词项"),
            x=alt.X(_x_field, title=_x_title),
            color=alt.Color(_color_field, title=_color_title, scale=alt.Scale(scheme="tealblues")),
            tooltip=["word", "accounts", "uses"],
        )
        .properties(title=f"账号简介 (Bio) 高频词 Top {_top_n}（全量核心账号 · 语区={_lang}）", height=max(320, _top_n * 15))
    )

    post_wf_chart = (
        alt.Chart(post_wf_df)
        .mark_bar()
        .encode(
            y=alt.Y("word:N", sort="-x", title="词项"),
            x=alt.X(_x_field, title=_x_title),
            color=alt.Color(_color_field, title=_color_title, scale=alt.Scale(scheme="oranges")),
            tooltip=["word", "accounts", "uses"],
        )
        .properties(title=f"独立主贴 (Posts) 高频词 Top {_top_n}（{_scope_note} · 语区={_lang}）", height=max(320, _top_n * 15))
    )

    _tok_note = (
        "当前为中文语区，采用无词典二字切分（偏向双字词）与英文词并行统计。"
        if _lang == "zh"
        else "已剔除链接、@提及、常见停用词与英语缩写后缀；未引入外部词典分词，仅供探索参考。"
    )
    mo.vstack(
        [
            mo.hstack(
                [
                    mo.ui.altair_chart(bio_wf_chart) if len(bio_wf_df) > 0 else mo.md("_该语区无 Bio 词频数据_"),
                    mo.ui.altair_chart(post_wf_chart) if len(post_wf_df) > 0 else mo.md("_该语区无主贴词频数据_"),
                ],
                widths="equal",
            ),
            mo.md(f"_{_tok_note}_"),
        ]
    )
    return

@app.cell
def _(mo):
    keyword_input = mo.ui.text(value="", label="按正文关键词过滤（留空显示高赞主贴）")
    lang_filter = mo.ui.dropdown(
        options=["ALL", "en", "ja", "zh", "de", "es", "fr", "pt", "ko", "ru", "pl"],
        value="ALL",
        label="语区过滤",
    )
    only_original = mo.ui.checkbox(value=True, label="仅看独立主贴（排除回复和引用）")
    mo.hstack([keyword_input, lang_filter, only_original])
    return keyword_input, lang_filter, only_original


@app.cell
def _(keyword_input, lang_filter, mo, only_original, query_pl):
    kw = keyword_input.value.strip()
    lf = lang_filter.value
    conditions = ["1=1"]
    params = []
    if only_original.value:
        conditions.append("p.reply_parent_uri IS NULL AND p.quote_uri IS NULL")
    if kw:
        conditions.append("lower(p.text) LIKE ?")
        params.append(f"%{kw.lower()}%")
    if lf != "ALL":
        conditions.append("list_contains(list_transform(p.langs, lambda x: lower(split_part(x, '-', 1))), ?)")
        params.append(lf)

    posts_df = query_pl(
        f"""
        SELECT
            a.handle,
            p.created_at,
            p.langs,
            p.like_count,
            p.repost_count,
            p.reply_count,
            COALESCE(p.embed_type, 'text') AS embed,
            p.text
        FROM posts p
        LEFT JOIN accounts a ON a.did = p.author_did
        WHERE {' AND '.join(conditions)}
        ORDER BY p.like_count DESC, p.created_at DESC
        LIMIT 100
        """,
        params,
    )

    mo.vstack(
        [
            mo.md(f"## 7. 贴文探索器（展示前 {len(posts_df)} 条）"),
            mo.ui.table(posts_df, selection=None),
        ]
    )
    return


@app.cell
def _(mo, query_pl):
    state_df = query_pl(
        """
        SELECT
            task_type,
            status,
            COUNT(*) AS accounts,
            SUM(pages_fetched) AS total_pages,
            SUM(items_fetched) AS total_items
        FROM crawl_state
        GROUP BY task_type, status
        ORDER BY task_type, status
        """
    )
    hop_df = query_pl(
        """
        SELECT
            COALESCE(hop, -1) AS hop,
            COUNT(*) AS accounts,
            ROUND(MEDIAN(followers_count), 0) AS median_followers,
            ROUND(MEDIAN(follows_count), 0) AS median_follows,
            ROUND(AVG(discovery_score), 3) AS avg_score
        FROM accounts
        WHERE is_core
        GROUP BY hop
        ORDER BY hop
        """
    )
    mo.accordion(
        {
            "采集诊断与滚雪球 Hop 分层（工程监控）": mo.vstack(
                [
                    mo.md("**任务完成与截断统计 (`crawl_state`)**"),
                    mo.ui.table(state_df, selection=None),
                    mo.md("**核心账号按滚雪球 Hop 分布**"),
                    mo.ui.table(hop_df, selection=None),
                ]
            )
        }
    )
    return


if __name__ == "__main__":
    app.run()
