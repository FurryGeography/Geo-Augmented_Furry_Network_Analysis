# Furry Geography Lab

`uv run marimo run dashboard.py` 默认按顺序只读打开 `data/furry_500k_final.duckdb` → `data/furry_200k.duckdb` → `data/furry_50k.duckdb` → `data/furry_lab.duckdb`（可在顶部路径框切换）。样本来自 Bluesky 种子账号的关注网络，不能据此认定个人身份、居住地或总体占比。

看板按 DID 计账号、按 URI 计作者贴文（含回复与引用，不含转发），互关占比以**实际观测到的圈内有向边**为分母。截断和失败均不是零活动；帖子页数上限作用于包含转发的 feed 项，不是作者贴文数。

### 目录结构

- `src/furry_geography_lab/cli.py`：CLI 入口（`furry-geography-lab`）
- `src/furry_geography_lab/collector.py`：多波次滚雪球采集、断点续翻与窗口管理
- `src/furry_geography_lab/db.py`：单写线程 DuckDB 引擎、ZSTD Parquet 分片与压实去重
- `src/furry_geography_lab/monitor.py`：内置实时 Web 监控与 `.progress.json` 快照
- `dashboard.py`：marimo 交互式分析看板
- `tests/`：续采、分片、游标失效回退与监控端点测试

### 扩至 20 万

`data/furry_200k.duckdb` 是从已完成的 50k 快照初始化的独立工作库。采集器只有一个 DuckDB 写入线程。不要覆盖已有工作库，也不要在写入时复制文件或让看板打开它。

查看进度：`tail -f data/crawl_200k.log`。**仅在任务已停止时**运行以下命令续采：

```sh
uv run furry-geography-lab --db data/furry_200k.duckdb --target-accounts 200000 \
  --days 365 --max-follows-pages 5 --max-posts-pages 4 --max-concurrency 35 --max-rpm 2800
```

新增贴文沿用原样本的时间窗和翻页上限。已经完成或截断的账号不会因此补齐；图关系与资料取各自抓取时的快照。任务结束后可在看板路径框切换到 200k 库。

### 扩至 50 万 · 近 1 年全量（Parquet 分片 + 断点续翻 + 实时监控）

为避免上亿级关注边与贴文导致 DuckDB 主键 ART 索引膨胀和写入瓶颈，大规模采集使用「精简 DuckDB（仅存 `crawl_meta`/`accounts`/`crawl_state`）+ 追加式 ZSTD Parquet 分片（存 `follows`/`posts`）」架构，保留 `data/furry_200k.duckdb` 原样只读不动。

1. **初始化 500k 工作区并开跑（支持断点续翻 & 内置 Web 监控页）**：

```sh
uv run furry-geography-lab \
  --init-from data/furry_200k.duckdb \
  --db data/furry_500k.duckdb \
  --shards-dir data/furry_500k_shards \
  --target-accounts 500000 \
  --days 365 \
  --max-follows-pages -1 \
  --max-posts-pages -1 \
  --resume-truncated \
  --retry-failed \
  --max-concurrency 35 \
  --max-rpm 2800 \
  --status-port 8765
```

- 实时监控页：浏览器打开 `http://127.0.0.1:8765`（每 3 秒刷新阶段、进度条、RPM/延迟曲线、分片体积与 ETA）；同份快照原子写入 `data/furry_500k.duckdb.progress.json`。
- 中断后续采：**去掉 `--init-from data/furry_200k.duckdb`** 重复执行上述命令即可，采集器会从 `crawl_state` 保存的游标直接续翻，不重抓已完成的页。

2. **采完后去重压实为看板只读 DuckDB**：

```sh
uv run furry-geography-lab \
  --db data/furry_500k.duckdb \
  --shards-dir data/furry_500k_shards \
  --compact-to data/furry_500k_final.duckdb \
  --memory-limit 12GB
```

压实完成后即可在 `dashboard.py` 顶部路径框切换到 `data/furry_500k_final.duckdb`。