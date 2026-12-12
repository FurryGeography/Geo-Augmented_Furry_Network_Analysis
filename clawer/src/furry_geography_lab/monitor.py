from __future__ import annotations

import json
import os
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dir_stats(directory: Path | None) -> tuple[int, int]:
    if directory is None or not directory.exists():
        return 0, 0
    count = 0
    total_bytes = 0
    try:
        for entry in os.scandir(directory):
            if entry.is_file() and entry.name.endswith(".parquet"):
                count += 1
                total_bytes += entry.stat().st_size
    except OSError:
        pass
    return count, total_bytes


_HTML_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Furry Geography Lab — 实时采集监控</title>
<style>
  :root {
    --bg: #0b1020; --card: #131a2e; --border: #24304d;
    --text: #e2e8f0; --muted: #94a3b8; --accent: #38bdf8;
    --green: #34d399; --amber: #fbbf24; --red: #f87171;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 20px; background: var(--bg); color: var(--text);
    font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    line-height: 1.45;
  }
  .wrap { max-width: 1200px; margin: 0 auto; }
  header {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline;
    gap: 12px; margin-bottom: 18px; border-bottom: 1px solid var(--border); padding-bottom: 12px;
  }
  h1 { margin: 0; font-size: 20px; font-weight: 600; }
  .badge {
    display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
    background: #1e293b; color: var(--accent); border: 1px solid var(--border);
  }
  .badge.running { color: var(--green); border-color: #14532d; background: #052e16; }
  .badge.completed { color: var(--accent); border-color: #0c4a6e; background: #082f49; }
  .badge.failed { color: var(--red); border-color: #7f1d1d; background: #450a0a; }
  .meta { color: var(--muted); font-size: 13px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .card {
    background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px;
  }
  .card h2 {
    margin: 0 0 10px 0; font-size: 13px; font-weight: 600; color: var(--muted); text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .kpi { font-size: 26px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .sub { font-size: 12px; color: var(--muted); margin-top: 4px; font-variant-numeric: tabular-nums; }
  .bar-bg { width: 100%; height: 10px; background: #1e293b; border-radius: 999px; overflow: hidden; margin: 8px 0 4px; }
  .bar-fill { height: 100%; background: linear-gradient(90deg, #0284c7, #38bdf8); transition: width 0.4s ease; }
  .bar-fill.green { background: linear-gradient(90deg, #059669, #34d399); }
  .bar-fill.amber { background: linear-gradient(90deg, #d97706, #fbbf24); }
  table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid #1e293b; }
  th { color: var(--muted); font-weight: 500; }
  .num { text-align: right; }
  svg.spark { width: 100%; height: 90px; display: block; }
  .events {
    max-height: 240px; overflow-y: auto; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px; background: #080d1a; border: 1px solid var(--border); border-radius: 8px; padding: 10px;
  }
  .ev { padding: 2px 0; border-bottom: 1px dashed #162038; white-space: pre-wrap; word-break: break-all; }
  .ev:last-child { border-bottom: none; }
  .ev-ts { color: var(--muted); margin-right: 8px; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Furry Geography Lab — 实时采集监控 <span id="statusBadge" class="badge">加载中</span></h1>
      <div class="meta" id="metaLine">—</div>
    </div>
    <div class="meta" id="clockLine">—</div>
  </header>

  <div class="card" style="margin-bottom: 16px;">
    <h2>当前阶段与目标进度</h2>
    <div style="display:flex; justify-content:space-between; align-items:baseline; flex-wrap:wrap; gap:8px;">
      <div style="font-size:17px; font-weight:600;" id="stageText">—</div>
      <div class="meta" id="etaText">ETA: —</div>
    </div>
    <div class="bar-bg"><div id="coreBar" class="bar-fill" style="width:0%"></div></div>
    <div class="sub" id="coreSub">—</div>
  </div>

  <div class="grid">
    <div class="card">
      <h2>实时吞吐 (RPM)</h2>
      <div class="kpi" id="rpm1m">—</div>
      <div class="sub" id="rpmSub">5m: — · 全程均速: —</div>
    </div>
    <div class="card">
      <h2>请求延迟 & 错误</h2>
      <div class="kpi" id="latMs">—</div>
      <div class="sub" id="errSub">总请求: — · 重试/失败: —</div>
    </div>
    <div class="card">
      <h2>关注边 (Follows)</h2>
      <div class="kpi" id="edgesTotal">—</div>
      <div class="sub" id="edgesSub">—</div>
    </div>
    <div class="card">
      <h2>作者贴文 (Posts)</h2>
      <div class="kpi" id="postsTotal">—</div>
      <div class="sub" id="postsSub">—</div>
    </div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h2>任务状态分布 (核心账号)</h2>
      <table>
        <thead><tr><th>任务</th><th class="num">完成</th><th class="num">截断</th><th class="num">进行中</th><th class="num">失败</th><th class="num">待采</th></tr></thead>
        <tbody id="taskTableBody"></tbody>
      </table>
      <div class="bar-bg" style="margin-top:12px;"><div id="followsBar" class="bar-fill green" style="width:0%"></div></div>
      <div class="sub" id="followsBarSub">Follows 完成率: —</div>
      <div class="bar-bg"><div id="postsBar" class="bar-fill amber" style="width:0%"></div></div>
      <div class="sub" id="postsBarSub">Posts 完成率: —</div>
    </div>
    <div class="card">
      <h2>存储与磁盘空间</h2>
      <table>
        <tbody id="storageBody"></tbody>
      </table>
    </div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h2>RPM 走势 (近 120 分钟)</h2>
      <svg id="rpmSpark" class="spark" viewBox="0 0 400 90" preserveAspectRatio="none"></svg>
      <div class="sub" id="rpmRange">—</div>
    </div>
    <div class="card">
      <h2>平均响应延迟 ms (近 120 分钟)</h2>
      <svg id="latSpark" class="spark" viewBox="0 0 400 90" preserveAspectRatio="none"></svg>
      <div class="sub" id="latRange">—</div>
    </div>
  </div>

  <div class="card">
    <h2>最近事件</h2>
    <div class="events" id="eventsBox">—</div>
  </div>
</div>
<script>
const fmtInt = (n) => (n == null ? '—' : Number(n).toLocaleString('en-US'));
const fmtBytes = (b) => {
  if (b == null) return '—';
  const u = ['B','KB','MB','GB','TB'];
  let i = 0, v = Number(b);
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return v.toFixed(v >= 100 ? 1 : 2) + ' ' + u[i];
};
const fmtDur = (sec) => {
  if (sec == null || !isFinite(sec) || sec < 0) return '—';
  sec = Math.round(sec);
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m ${s}s`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
};
function drawSpark(svgId, rangeId, values, color, unit) {
  const svg = document.getElementById(svgId);
  const rangeEl = document.getElementById(rangeId);
  if (!values || values.length === 0) {
    svg.innerHTML = '<text x="200" y="50" text-anchor="middle" fill="#64748b" font-size="12">等待采样...</text>';
    rangeEl.textContent = '暂无采样点';
    return;
  }
  const min = Math.min(...values), max = Math.max(...values);
  const span = Math.max(max - min, 1);
  const pts = values.map((v, idx) => {
    const x = values.length === 1 ? 200 : (idx / (values.length - 1)) * 392 + 4;
    const y = 84 - ((v - min) / span) * 74;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const fillPts = `4,86 ${pts} 396,86`;
  svg.innerHTML =
    `<polygon points="${fillPts}" fill="${color}" fill-opacity="0.14" />` +
    `<polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2" />`;
  rangeEl.textContent = `最小 ${min.toFixed(0)}${unit} · 最大 ${max.toFixed(0)}${unit} · 当前 ${values[values.length-1].toFixed(0)}${unit}（${values.length} 点）`;
}
async function refresh() {
  try {
    const r = await fetch('/api/progress', { cache: 'no-store' });
    const d = await r.json();
    const badge = document.getElementById('statusBadge');
    badge.textContent = d.status || 'unknown';
    badge.className = 'badge ' + (d.status || '');
    document.getElementById('metaLine').textContent =
      `DB: ${d.db_path} | Shards: ${d.shards_dir || 'disabled'} | PID: ${d.pid} | 已运行: ${fmtDur(d.elapsed_seconds)}`;
    document.getElementById('clockLine').textContent = `更新于 ${d.updated_at || '—'}`;

    const target = Math.max(d.target_accounts || 1, 1);
    const corePct = Math.min(100, (d.core_accounts / target) * 100);
    document.getElementById('stageText').textContent = `${d.stage || '—'}${d.stage_detail ? ' · ' + d.stage_detail : ''}`;
    const pagePart = d.stage_pages_est > 0
      ? `（本阶段已翻 ${fmtInt(d.stage_pages_done)} / ~${fmtInt(d.stage_pages_est)} 页 · 完结 ${fmtInt(d.stage_done_accounts)}/${fmtInt(d.stage_total_accounts)} 账号）`
      : (d.stage_total_accounts > 0 ? `（本阶段完结 ${fmtInt(d.stage_done_accounts)} / ${fmtInt(d.stage_total_accounts)} 账号）` : '');
    document.getElementById('etaText').textContent =
      (d.eta_seconds != null ? `当前阶段预计剩余: ${fmtDur(d.eta_seconds)}` : '当前阶段预计剩余: 计算中') + ' ' + pagePart;
    document.getElementById('coreBar').style.width = corePct.toFixed(2) + '%';
    document.getElementById('coreSub').textContent =
      `核心账号: ${fmtInt(d.core_accounts)} / ${fmtInt(d.target_accounts)} (${corePct.toFixed(1)}%) · 总画像账号: ${fmtInt(d.total_profiled_accounts)} · 当前 Wave: ${d.wave ?? '—'}`;

    document.getElementById('rpm1m').textContent = fmtInt(Math.round(d.rpm_1m || 0));
    document.getElementById('rpmSub').textContent =
      `5m均速: ${fmtInt(Math.round(d.rpm_5m || 0))} RPM · 本次均速: ${fmtInt(Math.round(d.rpm_avg || 0))} RPM`;
    document.getElementById('latMs').textContent = `${Math.round(d.avg_latency_ms || 0)} ms`;
    document.getElementById('errSub').textContent =
      `总请求: ${fmtInt(d.requests_total)} · HTTP错误: ${fmtInt(d.requests_http_err)} · 429: ${fmtInt(d.requests_429)} · 异常/重试: ${fmtInt(d.requests_failed)}`;

    document.getElementById('edgesTotal').textContent = fmtInt(d.total_edges);
    document.getElementById('edgesSub').textContent = `本次新增: +${fmtInt(d.session_edges)} · 翻页: ${fmtInt(d.session_follows_pages)}`;
    document.getElementById('postsTotal').textContent = fmtInt(d.total_posts);
    document.getElementById('postsSub').textContent = `本次新增: +${fmtInt(d.session_posts)} · 翻页: ${fmtInt(d.session_posts_pages)}`;

    const ts = d.tasks || {};
    const f = ts.follows || {}, p = ts.posts || {};
    document.getElementById('taskTableBody').innerHTML = [
      ['Follows', f],
      ['Posts', p],
    ].map(([name, t]) =>
      `<tr><td>${name}</td><td class="num">${fmtInt(t.done||0)}</td><td class="num">${fmtInt(t.truncated||0)}</td>` +
      `<td class="num">${fmtInt(t.in_progress||0)}</td><td class="num">${fmtInt(t.failed||0)}</td><td class="num">${fmtInt(t.pending||0)}</td></tr>`
    ).join('');

    const coreN = Math.max(d.core_accounts || 1, 1);
    const fPct = Math.min(100, ((f.done || 0) / coreN) * 100);
    const pPct = Math.min(100, ((p.done || 0) / coreN) * 100);
    document.getElementById('followsBar').style.width = fPct.toFixed(2) + '%';
    document.getElementById('followsBarSub').textContent = `Follows 彻底完成 (done): ${fmtInt(f.done||0)} / ${fmtInt(d.core_accounts||0)} (${fPct.toFixed(1)}%)`;
    document.getElementById('postsBar').style.width = pPct.toFixed(2) + '%';
    document.getElementById('postsBarSub').textContent = `Posts 彻底完成 (done): ${fmtInt(p.done||0)} / ${fmtInt(d.core_accounts||0)} (${pPct.toFixed(1)}%)`;

    const st = d.storage || {};
    document.getElementById('storageBody').innerHTML = [
      ['工作库 DuckDB', fmtBytes(st.db_bytes)],
      ['Follows 分片', `${fmtInt(st.follows_shards)} 个 · ${fmtBytes(st.follows_bytes)}`],
      ['Posts 分片', `${fmtInt(st.posts_shards)} 个 · ${fmtBytes(st.posts_bytes)}`],
      ['总占用 (DB+分片)', fmtBytes((st.db_bytes||0) + (st.follows_bytes||0) + (st.posts_bytes||0))],
      ['磁盘剩余空间', fmtBytes(st.disk_free_bytes)],
    ].map(([k, v]) => `<tr><td>${k}</td><td class="num">${v}</td></tr>`).join('');

    const hist = d.history || [];
    drawSpark('rpmSpark', 'rpmRange', hist.map(x => x.rpm), '#38bdf8', ' RPM');
    drawSpark('latSpark', 'latRange', hist.map(x => x.latency_ms), '#fbbf24', ' ms');

    const evs = d.events || [];
    document.getElementById('eventsBox').innerHTML = evs.length
      ? evs.slice().reverse().map(e => `<div class="ev"><span class="ev-ts">${e.ts}</span>${e.msg}</div>`).join('')
      : '暂无事件';
  } catch (err) {
    console.error(err);
  }
}
refresh();
setInterval(refresh, 3000);
</script>
</body>
</html>
"""


@dataclass(slots=True)
class _RequestSample:
    ts: float
    latency_ms: float


class ProgressMonitor:
    def __init__(
        self,
        db_path: Path,
        *,
        shards_dir: Path | None = None,
        target_accounts: int = 0,
        status_host: str = "127.0.0.1",
        status_port: int = 8765,
        progress_file: Path | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.shards_dir = Path(shards_dir) if shards_dir is not None else None
        self.progress_file = progress_file or self.db_path.with_suffix(self.db_path.suffix + ".progress.json")
        self.status_host = status_host
        self.status_port = status_port

        self._lock = threading.Lock()
        self._t0 = time.monotonic()
        self._started_at = _utc_iso()
        self._pid = os.getpid()

        self._status = "running"
        self._stage = "init"
        self._stage_detail = ""
        self._wave: int | None = None
        self._target_accounts = target_accounts
        self._core_accounts = 0
        self._total_profiled_accounts = 0
        self._total_edges = 0
        self._total_posts = 0
        self._session_edges = 0
        self._session_posts = 0
        self._session_follows_pages = 0
        self._session_posts_pages = 0
        self._tasks: dict[str, dict[str, int]] = {"follows": {}, "posts": {}}
        self._stage_done_items = 0
        self._stage_total_items = 0
        self._stage_pages_done = 0
        self._stage_pages_est = 0
        self._stage_started_at = time.monotonic()

        self._requests_total = 0
        self._requests_http_err = 0
        self._requests_429 = 0
        self._requests_failed = 0
        self._recent_reqs: deque[_RequestSample] = deque()
        self._history: deque[dict[str, float]] = deque(maxlen=120)
        self._events: deque[dict[str, str]] = deque(maxlen=40)
        self._last_hist_bucket = int(time.monotonic() // 60)

        self._server: ThreadingHTTPServer | None = None
        self._server_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._writer_thread: threading.Thread | None = None
        self.url: str | None = None

    def start(self) -> None:
        self.add_event(f"Monitor started (db={self.db_path}, target={self._target_accounts:,})")
        if self.status_port and self.status_port > 0:
            monitor = self

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self) -> None:
                    if self.path == "/" or self.path.startswith("/?"):
                        body = _HTML_PAGE.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    elif self.path.startswith("/api/progress"):
                        body = json.dumps(monitor.snapshot(), ensure_ascii=False).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    else:
                        self.send_response(404)
                        self.end_headers()

                def log_message(self, format: str, *args: Any) -> None:
                    return

            last_err: OSError | None = None
            for offset in range(20):
                candidate_port = self.status_port + offset
                try:
                    self._server = ThreadingHTTPServer((self.status_host, candidate_port), Handler)
                    actual_port = self._server.server_address[1]
                    self.url = f"http://{self.status_host}:{actual_port}"
                    if offset > 0:
                        self.add_event(f"Port {self.status_port} in use; switched Web monitor to {self.url}")
                    else:
                        self.add_event(f"Web monitor listening at {self.url}")
                    self._server_thread = threading.Thread(
                        target=self._server.serve_forever,
                        name="progress-http-server",
                        daemon=True,
                    )
                    self._server_thread.start()
                    last_err = None
                    break
                except OSError as exc:
                    last_err = exc
            if last_err is not None:
                self.add_event(
                    f"HTTP monitor bind failed on {self.status_host}:{self.status_port}-{self.status_port + 19}: {last_err}"
                )

        self._writer_thread = threading.Thread(
            target=self._periodic_flush_loop,
            name="progress-json-writer",
            daemon=True,
        )
        self._writer_thread.start()
        self.write_progress_file()

    def stop(self, final_status: str = "completed") -> None:
        with self._lock:
            self._status = final_status
        self._stop_event.set()
        self.write_progress_file()
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except OSError:
                pass
            self._server = None

    def _periodic_flush_loop(self) -> None:
        while not self._stop_event.wait(3.0):
            self._roll_history_if_needed()
            self.write_progress_file()

    def _prune_recent_locked(self, now: float) -> None:
        cutoff = now - 300.0
        while self._recent_reqs and self._recent_reqs[0].ts < cutoff:
            self._recent_reqs.popleft()

    def _roll_history_if_needed(self) -> None:
        now = time.monotonic()
        bucket = int(now // 60)
        with self._lock:
            if bucket <= self._last_hist_bucket:
                return
            self._prune_recent_locked(now)
            cutoff_1m = now - 60.0
            reqs_1m = [r for r in self._recent_reqs if r.ts >= cutoff_1m]
            rpm = float(len(reqs_1m))
            lat = sum(r.latency_ms for r in reqs_1m) / len(reqs_1m) if reqs_1m else 0.0
            self._history.append({"rpm": round(rpm, 1), "latency_ms": round(lat, 1)})
            self._last_hist_bucket = bucket

    def record_request(self, *, status_code: int | None, latency_ms: float, failed: bool = False) -> None:
        now = time.monotonic()
        with self._lock:
            self._requests_total += 1
            if failed:
                self._requests_failed += 1
            elif status_code is not None and status_code != 200:
                self._requests_http_err += 1
                if status_code == 429:
                    self._requests_429 += 1
            self._recent_reqs.append(_RequestSample(ts=now, latency_ms=latency_ms))
            self._prune_recent_locked(now)

    def add_session_counts(
        self,
        *,
        edges: int = 0,
        posts: int = 0,
        follows_pages: int = 0,
        posts_pages: int = 0,
    ) -> None:
        with self._lock:
            self._session_edges += edges
            self._session_posts += posts
            self._session_follows_pages += follows_pages
            self._session_posts_pages += posts_pages
            self._stage_pages_done += follows_pages + posts_pages
            self._total_edges += edges
            self._total_posts += posts

    def set_stage(
        self,
        stage: str,
        *,
        detail: str = "",
        wave: int | None = None,
        stage_done: int | None = None,
        stage_total: int | None = None,
        stage_pages_est: int | None = None,
        reset_stage_timer: bool = False,
    ) -> None:
        with self._lock:
            self._stage = stage
            self._stage_detail = detail
            if wave is not None:
                self._wave = wave
            if stage_done is not None:
                self._stage_done_items = stage_done
            if stage_total is not None:
                self._stage_total_items = stage_total
            if stage_pages_est is not None:
                self._stage_pages_est = stage_pages_est
                self._stage_pages_done = 0
            elif reset_stage_timer:
                self._stage_pages_est = 0
                self._stage_pages_done = 0
            if reset_stage_timer:
                self._stage_started_at = time.monotonic()

    def update_stage_progress(self, done: int, total: int, detail: str | None = None) -> None:
        with self._lock:
            self._stage_done_items = done
            self._stage_total_items = total
            if detail is not None:
                self._stage_detail = detail

    def sync_db_totals(
        self,
        *,
        core_accounts: int,
        total_profiled_accounts: int,
        total_edges: int,
        total_posts: int,
        tasks: dict[str, dict[str, int]],
    ) -> None:
        with self._lock:
            self._core_accounts = core_accounts
            self._total_profiled_accounts = total_profiled_accounts
            self._total_edges = total_edges
            self._total_posts = total_posts
            self._tasks = tasks

    def add_event(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        with self._lock:
            self._events.append({"ts": ts, "msg": msg})

    def snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            self._prune_recent_locked(now)
            elapsed = max(0.001, now - self._t0)
            cutoff_1m = now - 60.0
            reqs_1m = [r for r in self._recent_reqs if r.ts >= cutoff_1m]
            win_1m = min(60.0, elapsed)
            win_5m = min(300.0, elapsed)
            rpm_1m = (len(reqs_1m) / max(win_1m, 1.0)) * 60.0
            rpm_5m = (len(self._recent_reqs) / max(win_5m, 1.0)) * 60.0
            rpm_avg = (self._requests_total / elapsed) * 60.0
            avg_lat = (
                sum(r.latency_ms for r in reqs_1m) / len(reqs_1m)
                if reqs_1m
                else (
                    sum(r.latency_ms for r in self._recent_reqs) / len(self._recent_reqs)
                    if self._recent_reqs
                    else 0.0
                )
            )
            eta_seconds: float | None = None
            if self._stage_pages_est > 0 and self._stage_pages_done >= 20 and rpm_5m > 0:
                rem_pages = max(0, self._stage_pages_est - self._stage_pages_done)
                eta_seconds = rem_pages / (rpm_5m / 60.0)
            elif self._stage_total_items > 0 and self._stage_done_items >= 20:
                stage_elapsed = now - self._stage_started_at
                rate = self._stage_done_items / max(stage_elapsed, 1.0)
                rem = max(0, self._stage_total_items - self._stage_done_items)
                if rate > 0:
                    eta_seconds = rem / rate

            data: dict[str, Any] = {
                "status": self._status,
                "url": self.url,
                "pid": self._pid,
                "db_path": str(self.db_path),
                "shards_dir": str(self.shards_dir) if self.shards_dir else None,
                "started_at": self._started_at,
                "updated_at": _utc_iso(),
                "elapsed_seconds": round(elapsed, 1),
                "stage": self._stage,
                "stage_detail": self._stage_detail,
                "stage_done_accounts": self._stage_done_items,
                "stage_total_accounts": self._stage_total_items,
                "stage_pages_done": self._stage_pages_done,
                "stage_pages_est": self._stage_pages_est,
                "wave": self._wave,
                "target_accounts": self._target_accounts,
                "core_accounts": self._core_accounts,
                "total_profiled_accounts": self._total_profiled_accounts,
                "total_edges": self._total_edges,
                "total_posts": self._total_posts,
                "session_edges": self._session_edges,
                "session_posts": self._session_posts,
                "session_follows_pages": self._session_follows_pages,
                "session_posts_pages": self._session_posts_pages,
                "requests_total": self._requests_total,
                "requests_http_err": self._requests_http_err,
                "requests_429": self._requests_429,
                "requests_failed": self._requests_failed,
                "rpm_1m": round(rpm_1m, 1),
                "rpm_5m": round(rpm_5m, 1),
                "rpm_avg": round(rpm_avg, 1),
                "avg_latency_ms": round(avg_lat, 1),
                "eta_seconds": round(eta_seconds, 1) if eta_seconds is not None else None,
                "tasks": {k: dict(v) for k, v in self._tasks.items()},
                "history": list(self._history),
                "events": list(self._events),
            }

        db_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
        f_shards, f_bytes = _dir_stats(self.shards_dir / "follows" if self.shards_dir else None)
        p_shards, p_bytes = _dir_stats(self.shards_dir / "posts" if self.shards_dir else None)
        disk_target = self.shards_dir if (self.shards_dir and self.shards_dir.exists()) else self.db_path.parent
        try:
            disk_free = shutil.disk_usage(disk_target).free
        except OSError:
            disk_free = 0
        data["storage"] = {
            "db_bytes": db_bytes,
            "follows_shards": f_shards,
            "follows_bytes": f_bytes,
            "posts_shards": p_shards,
            "posts_bytes": p_bytes,
            "disk_free_bytes": disk_free,
        }
        return data

    def write_progress_file(self) -> None:
        try:
            snap = self.snapshot()
            self.progress_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.progress_file.with_suffix(self.progress_file.suffix + ".tmp")
            tmp.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.progress_file)
        except OSError:
            pass
