from __future__ import annotations

import json
import logging
import time
import urllib.parse
import uuid
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

from crawlee import ConcurrencySettings, Request
from crawlee.configuration import Configuration
from crawlee.crawlers import HttpCrawler, HttpCrawlingContext
from crawlee.storage_clients import MemoryStorageClient
from crawlee.storages import RequestQueue

from furry_geography_lab.db import DuckDBWriter, utcnow
from furry_geography_lab.monitor import ProgressMonitor

API_BASE = "https://public.api.bsky.app/xrpc"

# Multi-region verified Bluesky furry seeds (EN fursuit/art, JP kemono, CN furry)
DEFAULT_SEEDS: tuple[str, ...] = (
    "did:plc:bmepvlstfkixr474v327c7u6",  # sarahcatfursuits.com
    "did:plc:rsoizxctg3qfarqb52rs2hds",  # beastlabs.bsky.social
    "did:plc:26wrwpwlofmyqvcpzr3m2mww",  # gnollpatrol.bsky.social
    "did:plc:l25fv6naqxt3wevatnszmw7w",  # furryfootage.bsky.social
    "did:plc:omqg3io6kvrtui3x2rijlh6j",  # affentoasty.bsky.social
    "did:plc:o2hxvm4ieuwfalle2ubs5zh3",  # awesomechipz.itch.io
    "did:plc:j4vtrp64tffd24spo6qd5cs4",  # reonufa.bsky.social
    "did:plc:dxysa6ay5tyvkkuoy6vf6mhp",  # wintfursuit.bsky.social
    "did:plc:kckae5icebdmqkhplob3kqz7",  # kuroganehaku51.bsky.social
    "did:plc:ulby3zfiofbgv6y6p7syuubx",  # bsky.sheelfonis.dog
    "did:plc:h7ckvpgdcnlbxfzgzynjnzlu",  # foxpos.bsky.social
    "did:plc:we2rgxvxyrmn23yz6m7wnvrn",  # ryoufuchi.bsky.social
)

logger = logging.getLogger("furry_geography_lab")


@dataclass(slots=True)
class CrawlConfig:
    db_path: Path = Path("data/furry_lab.duckdb")
    shards_dir: Path | None = None
    seeds: tuple[str, ...] = DEFAULT_SEEDS
    target_accounts: int = 1000
    days: int = 365
    max_follows_pages: int = 5
    seed_followers_pages: int = 2
    max_posts_pages: int = 5
    max_followers_filter: int = 100_000
    max_concurrency: int = 20
    max_rpm: int = 1800
    skip_posts: bool = False
    resume_truncated: bool = False
    retry_failed: bool = False
    epoch_request_budget: int = 50_000
    window_size: int = 500
    status_host: str = "127.0.0.1"
    status_port: int = 0
    memory_limit: str = "8GB"
    db_threads: int = 8


@dataclass(slots=True)
class ResumeTask:
    did: str
    cursor: str | None = None
    pages_fetched: int = 0
    items_fetched: int = 0
    est_remaining_pages: int = 1


def _has_more_pages(page: int, max_pages: int) -> bool:
    return max_pages < 0 or page < max_pages


def _is_enabled(max_pages: int) -> bool:
    return max_pages != 0


def _validate_budget(stored_raw: str | None, requested: int, key: str, allow_expand: bool) -> None:
    if not allow_expand:
        if stored_raw != str(requested):
            raise ValueError(f"Cannot resume: stored {key}={stored_raw!r}, requested {requested}")
        return
    if stored_raw is None:
        raise ValueError(f"Cannot resume: missing stored {key}")
    try:
        stored = int(stored_raw)
    except ValueError as exc:
        raise ValueError(f"Cannot resume: invalid stored {key}={stored_raw!r}") from exc
    if stored == requested:
        return
    if stored < 0 and requested >= 0:
        raise ValueError(f"Cannot resume: cannot shrink unlimited {key}={stored} to {requested}")
    if requested >= 0 and stored >= 0 and requested < stored:
        raise ValueError(f"Cannot resume: cannot shrink {key} from {stored} to {requested}")


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _profile_row(
    profile: dict[str, Any],
    *,
    is_core: bool = False,
    hop: int | None = None,
    discovery_score: float | None = None,
) -> tuple[Any, ...]:
    labels = [
        lbl.get("val", "")
        for lbl in (profile.get("labels") or [])
        if isinstance(lbl, dict) and lbl.get("val")
    ]
    return (
        profile["did"],
        profile.get("handle"),
        profile.get("displayName"),
        profile.get("description"),
        profile.get("followersCount"),
        profile.get("followsCount"),
        profile.get("postsCount"),
        _parse_iso(profile.get("createdAt")),
        _parse_iso(profile.get("indexedAt")),
        labels,
        is_core,
        hop,
        discovery_score,
        "ok",
        utcnow(),
    )


def _extract_embed_info(record: dict[str, Any]) -> tuple[bool, str | None, list[str], str | None]:
    embed = record.get("embed")
    if not isinstance(embed, dict):
        return False, None, [], None
    etype = embed.get("$type", "")
    short = etype.split("#")[0].rsplit(".", 1)[-1] if etype else None
    alt_texts: list[str] = []
    quote_uri: str | None = None
    has_media = False

    def collect_media(obj: dict[str, Any]) -> None:
        nonlocal has_media
        mtype = obj.get("$type", "")
        if "images" in mtype:
            has_media = True
            for img in obj.get("images") or []:
                if isinstance(img, dict) and img.get("alt"):
                    alt_texts.append(str(img["alt"]))
        elif "video" in mtype:
            has_media = True
            if obj.get("alt"):
                alt_texts.append(str(obj["alt"]))

    if etype.startswith("app.bsky.embed.recordWithMedia"):
        rec = (embed.get("record") or {}).get("record") or {}
        if isinstance(rec, dict) and rec.get("uri"):
            quote_uri = rec["uri"]
        if isinstance(embed.get("media"), dict):
            collect_media(embed["media"])
    elif etype.startswith("app.bsky.embed.record"):
        rec = embed.get("record") or {}
        if isinstance(rec, dict) and rec.get("uri"):
            quote_uri = rec["uri"]
    else:
        collect_media(embed)

    return has_media, short, alt_texts, quote_uri


def _extract_facets(record: dict[str, Any]) -> tuple[list[str], list[str]]:
    mentions: list[str] = []
    tags: list[str] = []
    for facet in record.get("facets") or []:
        if not isinstance(facet, dict):
            continue
        for feat in facet.get("features") or []:
            if not isinstance(feat, dict):
                continue
            ftype = feat.get("$type", "")
            if ftype.endswith("#mention") and feat.get("did"):
                mentions.append(str(feat["did"]))
            elif ftype.endswith("#tag") and feat.get("tag"):
                tags.append(str(feat["tag"]).lower())
    return mentions, tags


def _post_row(item: dict[str, Any], collected_at: datetime) -> tuple[Any, ...] | None:
    post = item.get("post")
    if not isinstance(post, dict):
        return None
    record = post.get("record")
    if not isinstance(record, dict):
        return None
    author = post.get("author") or {}
    author_did = author.get("did")
    uri = post.get("uri")
    if not uri or not author_did:
        return None

    reply = record.get("reply") or {}
    reply_root_uri = (reply.get("root") or {}).get("uri") if isinstance(reply, dict) else None
    reply_parent_uri = (reply.get("parent") or {}).get("uri") if isinstance(reply, dict) else None

    has_media, embed_type, alt_texts, quote_uri = _extract_embed_info(record)
    mentions, tags = _extract_facets(record)
    langs = [str(lang) for lang in (record.get("langs") or []) if lang]

    return (
        uri,
        post.get("cid"),
        author_did,
        _parse_iso(record.get("createdAt")),
        _parse_iso(post.get("indexedAt")),
        record.get("text") or "",
        langs,
        reply_root_uri,
        reply_parent_uri,
        quote_uri,
        has_media,
        embed_type,
        alt_texts,
        mentions,
        tags,
        post.get("likeCount") or 0,
        post.get("repostCount") or 0,
        post.get("replyCount") or 0,
        post.get("quoteCount") or 0,
        collected_at,
    )


def _chunked(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _crawler_avg_latency_ms(crawler: HttpCrawler) -> float:
    try:
        state = getattr(getattr(crawler, "statistics", None), "state", None)
        avg_dur = getattr(state, "request_avg_finished_duration", None)
        if isinstance(avg_dur, timedelta):
            return avg_dur.total_seconds() * 1000.0
    except Exception:
        return 0.0
    return 0.0


@asynccontextmanager
async def _open_crawler(cfg: CrawlConfig):
    mem = MemoryStorageClient()
    crawlee_cfg = Configuration(
        purge_on_start=True,
        log_level="WARNING",
    )
    rq = await RequestQueue.open(
        name=f"rq-{uuid.uuid4().hex[:12]}",
        storage_client=mem,
        configuration=crawlee_cfg,
    )
    crawler = HttpCrawler(
        storage_client=mem,
        request_manager=rq,
        configuration=crawlee_cfg,
        concurrency_settings=ConcurrencySettings(
            min_concurrency=min(5, cfg.max_concurrency),
            max_concurrency=cfg.max_concurrency,
            desired_concurrency=cfg.max_concurrency,
            max_tasks_per_minute=float(cfg.max_rpm),
        ),
        max_request_retries=3,
        use_session_pool=False,
        retry_on_blocked=False,
        ignore_http_error_status_codes=[400, 404],
        configure_logging=False,
        status_message_logging_interval=timedelta(seconds=300),
    )
    try:
        yield crawler, rq
    finally:
        try:
            await rq.drop()
        except Exception:
            pass


async def _sync_monitor(writer: DuckDBWriter, monitor: ProgressMonitor | None) -> None:
    if monitor is None:
        return
    core_n, prof_n = (
        await writer.query(
            """
            SELECT
                COUNT(*) FILTER (WHERE is_core),
                COUNT(*)
            FROM accounts
            """
        )
    )[0]
    state_rows = await writer.query(
        """
        SELECT s.task_type, s.status, COUNT(*)
        FROM crawl_state s
        JOIN accounts a ON a.did = s.did AND a.is_core
        WHERE s.task_type IN ('follows', 'posts')
        GROUP BY 1, 2
        """
    )
    tasks: dict[str, dict[str, int]] = {
        "follows": {"done": 0, "truncated": 0, "in_progress": 0, "failed": 0, "pending": 0},
        "posts": {"done": 0, "truncated": 0, "in_progress": 0, "failed": 0, "pending": 0},
    }
    for task_type, status, cnt in state_rows:
        if task_type in tasks:
            tasks[task_type][status] = int(cnt)
    for task_type, bucket in tasks.items():
        tracked = bucket["done"] + bucket["truncated"] + bucket["in_progress"] + bucket["failed"]
        bucket["pending"] = max(0, int(core_n) - tracked)
    edges_n, posts_n = await writer.fast_row_counts()
    monitor.sync_db_totals(
        core_accounts=int(core_n),
        total_profiled_accounts=int(prof_n),
        total_edges=int(edges_n),
        total_posts=int(posts_n),
        tasks=tasks,
    )


async def _load_pending_tasks(
    writer: DuckDBWriter,
    *,
    task_type: str,
    max_pages: int,
    resume_truncated: bool,
    retry_failed: bool,
) -> list[ResumeTask]:
    if not _is_enabled(max_pages):
        return []
    conds = ["s.status IS NULL", "s.status = 'in_progress'"]
    params: list[Any] = [task_type]
    if resume_truncated:
        if max_pages < 0:
            conds.append("s.status = 'truncated'")
        else:
            conds.append("(s.status = 'truncated' AND COALESCE(s.pages_fetched, 0) < ?)")
            params.append(max_pages)
    if retry_failed:
        conds.append("s.status = 'failed'")
    order_col = "a.follows_count" if task_type == "follows" else "a.posts_count"
    rows = await writer.query(
        f"""
        SELECT
            a.did,
            s.cursor,
            COALESCE(s.pages_fetched, 0) AS pages_fetched,
            COALESCE(s.items_fetched, 0) AS items_fetched,
            COALESCE({order_col}, 0) AS reported_total
        FROM accounts a
        LEFT JOIN crawl_state s
            ON s.did = a.did AND s.task_type = ?
        WHERE a.is_core
          AND ({' OR '.join(conds)})
        ORDER BY COALESCE({order_col}, 0) DESC, a.did
        """,
        params,
    )
    tasks: list[ResumeTask] = []
    for r in rows:
        pages_done = int(r[2] or 0)
        items_done = int(r[3] or 0)
        reported = int(r[4] or 0)
        if task_type == "follows":
            rem_items = max(0, reported - items_done)
            est_pages = max(1, (rem_items + 99) // 100)
            if max_pages > 0:
                est_pages = min(est_pages, max(1, max_pages - pages_done))
        else:
            est_pages = 0
        tasks.append(
            ResumeTask(
                did=str(r[0]),
                cursor=str(r[1]) if r[1] else None,
                pages_fetched=pages_done,
                items_fetched=items_done,
                est_remaining_pages=est_pages,
            )
        )
    return tasks


async def _fetch_profiles(
    writer: DuckDBWriter,
    cfg: CrawlConfig,
    dids: list[str],
    *,
    stage_name: str,
    mark_core: bool = False,
    hop: int | None = None,
    score: float | None = None,
    monitor: ProgressMonitor | None = None,
) -> int:
    if not dids:
        return 0
    fetched = 0
    async with _open_crawler(cfg) as (crawler, _):

        @crawler.router.default_handler
        async def handle(context: HttpCrawlingContext) -> None:
            nonlocal fetched
            batch_dids = list(cast(list[str], context.request.user_data["dids"]))
            status_code = context.http_response.status_code
            if monitor is not None:
                monitor.record_request(status_code=status_code, latency_ms=_crawler_avg_latency_ms(crawler))
            if status_code != 200:
                now = utcnow()
                writer.enqueue_accounts(
                    [
                        (d, None, None, None, None, None, None, None, None, [], mark_core, hop, score, f"http_{status_code}", now)
                        for d in batch_dids
                    ]
                )
                return
            payload = json.loads(await context.http_response.read())
            profiles = payload.get("profiles") or []
            found = set()
            rows = []
            for prof in profiles:
                did = prof.get("did")
                if not did:
                    continue
                found.add(did)
                rows.append(_profile_row(prof, is_core=mark_core, hop=hop, discovery_score=score))
            now = utcnow()
            for missing_did in batch_dids:
                if missing_did not in found:
                    rows.append(
                        (missing_did, None, None, None, None, None, None, None, None, [], mark_core, hop, score, "not_found", now)
                    )
            writer.enqueue_accounts(rows)
            fetched += len(found)

        @crawler.failed_request_handler
        async def on_failed(context: Any, error: Exception) -> None:
            if monitor is not None:
                monitor.record_request(status_code=None, latency_ms=0.0, failed=True)

        requests = []
        for idx, batch in enumerate(_chunked(dids, 25)):
            qs = "&".join(f"actors={urllib.parse.quote(d, safe='')}" for d in batch)
            requests.append(
                Request.from_url(
                    f"{API_BASE}/app.bsky.actor.getProfiles?{qs}",
                    unique_key=f"{stage_name}:p{idx}",
                    user_data={"dids": batch},
                )
            )
        await crawler.run(requests)
    await writer.flush()
    return fetched


async def _fetch_graph(
    writer: DuckDBWriter,
    cfg: CrawlConfig,
    tasks: list[ResumeTask],
    *,
    edge_kind: str,  # 'follows' | 'followers'
    max_pages: int,
    stage_name: str,
    monitor: ProgressMonitor | None = None,
) -> tuple[int, int]:
    if not tasks or not _is_enabled(max_pages):
        return 0, 0
    endpoint = "app.bsky.graph.getFollows" if edge_kind == "follows" else "app.bsky.graph.getFollowers"
    list_key = "follows" if edge_kind == "follows" else "followers"

    pending: deque[ResumeTask] = deque(tasks)
    total_tasks = len(tasks)
    completed_tasks = 0
    total_pages = 0
    total_edges = 0
    epoch = 0
    budget = max(1, cfg.epoch_request_budget)
    window = max(cfg.max_concurrency, cfg.window_size)

    while pending:
        epoch += 1
        epoch_dispatched = 0
        epoch_pages = 0
        epoch_edges = 0
        paused: list[ResumeTask] = []
        interrupted = False

        async with _open_crawler(cfg) as (crawler, rq):

            def build_request(task: ResumeTask, restarted: bool = False) -> Request:
                next_page = task.pages_fetched + 1
                params: dict[str, Any] = {"actor": task.did, "limit": 100}
                if task.cursor:
                    params["cursor"] = task.cursor
                qs = urllib.parse.urlencode(params)
                suffix = ":r1" if restarted else ""
                return Request.from_url(
                    f"{API_BASE}/{endpoint}?{qs}",
                    unique_key=f"{stage_name}:e{epoch}:{edge_kind}:{task.did}:p{next_page}{suffix}",
                    user_data={
                        "did": task.did,
                        "page": next_page,
                        "items": task.items_fetched,
                        "prev_cursor": task.cursor,
                        "restarted_from_p1": restarted,
                    },
                )

            async def dispatch_next(context: Any) -> None:
                nonlocal epoch_dispatched
                if pending and epoch_dispatched < budget:
                    nxt = pending.popleft()
                    epoch_dispatched += 1
                    await context.add_requests([build_request(nxt)])

            @crawler.router.default_handler
            async def handle(context: HttpCrawlingContext) -> None:
                nonlocal epoch_dispatched, epoch_pages, epoch_edges, total_pages, total_edges, completed_tasks
                ud = cast(dict[str, Any], context.request.user_data)
                did = str(ud["did"])
                page = int(ud["page"])
                prev_items = int(ud["items"])
                prev_cursor = ud.get("prev_cursor")
                restarted = bool(ud.get("restarted_from_p1"))
                status_code = context.http_response.status_code
                now = utcnow()

                if monitor is not None:
                    monitor.record_request(status_code=status_code, latency_ms=_crawler_avg_latency_ms(crawler))

                if status_code == 400 and prev_cursor and not restarted:
                    epoch_dispatched += 1
                    await context.add_requests([build_request(ResumeTask(did=did), restarted=True)])
                    return

                if status_code != 200:
                    writer.enqueue_state(
                        [(did, edge_kind, "failed", prev_cursor, page - 1, prev_items, f"http_{status_code}", now)]
                    )
                    completed_tasks += 1
                    if monitor is not None:
                        monitor.update_stage_progress(completed_tasks, total_tasks)
                    await dispatch_next(context)
                    return

                payload = json.loads(await context.http_response.read())
                actors = payload.get(list_key) or []
                cursor = payload.get("cursor")
                edge_rows = []
                for actor in actors:
                    other_did = actor.get("did")
                    if not other_did or other_did == did:
                        continue
                    if edge_kind == "follows":
                        edge_rows.append((did, other_did, "follows", now))
                    else:
                        edge_rows.append((other_did, did, "followers", now))

                writer.enqueue_follows(edge_rows)
                new_items = prev_items + len(edge_rows)
                epoch_pages += 1
                epoch_edges += len(edge_rows)
                total_pages += 1
                total_edges += len(edge_rows)
                if monitor is not None:
                    monitor.add_session_counts(edges=len(edge_rows), follows_pages=1)

                if cursor and actors and _has_more_pages(page, max_pages):
                    writer.enqueue_state([(did, edge_kind, "in_progress", cursor, page, new_items, None, now)])
                    next_task = ResumeTask(did=did, cursor=cursor, pages_fetched=page, items_fetched=new_items)
                    if epoch_dispatched < budget:
                        epoch_dispatched += 1
                        await context.add_requests([build_request(next_task, restarted=restarted)])
                    else:
                        paused.append(next_task)
                else:
                    status = "truncated" if (cursor and actors and not _has_more_pages(page, max_pages)) else "done"
                    writer.enqueue_state([(did, edge_kind, status, cursor, page, new_items, None, now)])
                    completed_tasks += 1
                    if monitor is not None:
                        monitor.update_stage_progress(completed_tasks, total_tasks)
                    await dispatch_next(context)

            @crawler.failed_request_handler
            async def on_failed(context: Any, error: Exception) -> None:
                nonlocal completed_tasks
                if monitor is not None:
                    monitor.record_request(status_code=None, latency_ms=0.0, failed=True)
                completed_tasks += 1
                if monitor is not None:
                    monitor.update_stage_progress(completed_tasks, total_tasks)
                await dispatch_next(context)

            initial: list[Request] = []
            seed_n = min(len(pending), window, budget)
            for _ in range(seed_n):
                t = pending.popleft()
                epoch_dispatched += 1
                initial.append(build_request(t))

            await crawler.run(initial)
            interrupted = not await rq.is_empty()
        await writer.flush()
        if interrupted:
            raise KeyboardInterrupt

        for t in reversed(paused):
            pending.appendleft(t)

        await _sync_monitor(writer, monitor)
        if pending or epoch > 1:
            msg = (
                f"{stage_name} epoch {epoch}: +{epoch_pages} pages, +{epoch_edges} edges "
                f"(accounts {completed_tasks}/{total_tasks}, paused={len(paused)}, remaining={len(pending)})"
            )
            logger.info(msg)
            if monitor is not None:
                monitor.add_event(msg)

    return total_pages, total_edges


async def _fetch_posts(
    writer: DuckDBWriter,
    cfg: CrawlConfig,
    tasks: list[ResumeTask],
    *,
    cutoff: datetime,
    window_end: datetime,
    monitor: ProgressMonitor | None = None,
) -> tuple[int, int]:
    if not tasks or not _is_enabled(cfg.max_posts_pages):
        return 0, 0

    pending: deque[ResumeTask] = deque(tasks)
    total_tasks = len(tasks)
    completed_tasks = 0
    total_pages = 0
    total_posts = 0
    epoch = 0
    budget = max(1, cfg.epoch_request_budget)
    window = max(cfg.max_concurrency, cfg.window_size)

    while pending:
        epoch += 1
        epoch_dispatched = 0
        epoch_pages = 0
        epoch_posts = 0
        paused: list[ResumeTask] = []
        interrupted = False

        async with _open_crawler(cfg) as (crawler, rq):

            def build_request(task: ResumeTask, restarted: bool = False) -> Request:
                next_page = task.pages_fetched + 1
                params: dict[str, Any] = {
                    "actor": task.did,
                    "limit": 100,
                    "filter": "posts_with_replies",
                }
                if task.cursor:
                    params["cursor"] = task.cursor
                qs = urllib.parse.urlencode(params)
                suffix = ":r1" if restarted else ""
                return Request.from_url(
                    f"{API_BASE}/app.bsky.feed.getAuthorFeed?{qs}",
                    unique_key=f"posts:e{epoch}:{task.did}:p{next_page}{suffix}",
                    user_data={
                        "did": task.did,
                        "page": next_page,
                        "items": task.items_fetched,
                        "prev_cursor": task.cursor,
                        "restarted_from_p1": restarted,
                    },
                )

            async def dispatch_next(context: Any) -> None:
                nonlocal epoch_dispatched
                if pending and epoch_dispatched < budget:
                    nxt = pending.popleft()
                    epoch_dispatched += 1
                    await context.add_requests([build_request(nxt)])

            @crawler.router.default_handler
            async def handle(context: HttpCrawlingContext) -> None:
                nonlocal epoch_dispatched, epoch_pages, epoch_posts, total_pages, total_posts, completed_tasks
                ud = cast(dict[str, Any], context.request.user_data)
                did = str(ud["did"])
                page = int(ud["page"])
                prev_items = int(ud["items"])
                prev_cursor = ud.get("prev_cursor")
                restarted = bool(ud.get("restarted_from_p1"))
                status_code = context.http_response.status_code
                now = utcnow()

                if monitor is not None:
                    monitor.record_request(status_code=status_code, latency_ms=_crawler_avg_latency_ms(crawler))

                if status_code == 400 and prev_cursor and not restarted:
                    epoch_dispatched += 1
                    await context.add_requests([build_request(ResumeTask(did=did), restarted=True)])
                    return

                if status_code != 200:
                    writer.enqueue_state(
                        [(did, "posts", "failed", prev_cursor, page - 1, prev_items, f"http_{status_code}", now)]
                    )
                    completed_tasks += 1
                    if monitor is not None:
                        monitor.update_stage_progress(completed_tasks, total_tasks)
                    await dispatch_next(context)
                    return

                payload = json.loads(await context.http_response.read())
                feed = payload.get("feed") or []
                cursor = payload.get("cursor")
                post_rows = []
                consecutive_old = 0
                reached_cutoff = False

                for entry in feed:
                    reason = entry.get("reason")
                    rtype = reason.get("$type", "") if isinstance(reason, dict) else ""
                    if rtype.endswith("#reasonRepost"):
                        continue
                    is_pin = rtype.endswith("#reasonPin")

                    row = _post_row(entry, now)
                    if row is None or row[2] != did:
                        continue

                    created_at: datetime | None = row[3]
                    indexed_at: datetime | None = row[4]
                    effective_dt = created_at or indexed_at

                    if effective_dt is not None and cutoff <= effective_dt <= window_end:
                        post_rows.append(row)
                    if is_pin:
                        continue

                    both_old = (
                        (created_at is not None and created_at < cutoff)
                        and (indexed_at is None or indexed_at < cutoff)
                    )
                    if both_old:
                        consecutive_old += 1
                        if consecutive_old >= 3:
                            reached_cutoff = True
                            break
                    else:
                        consecutive_old = 0

                writer.enqueue_posts(post_rows)
                new_items = prev_items + len(post_rows)
                epoch_pages += 1
                epoch_posts += len(post_rows)
                total_pages += 1
                total_posts += len(post_rows)
                if monitor is not None:
                    monitor.add_session_counts(posts=len(post_rows), posts_pages=1)

                if cursor and feed and not reached_cutoff and _has_more_pages(page, cfg.max_posts_pages):
                    writer.enqueue_state([(did, "posts", "in_progress", cursor, page, new_items, None, now)])
                    next_task = ResumeTask(did=did, cursor=cursor, pages_fetched=page, items_fetched=new_items)
                    if epoch_dispatched < budget:
                        epoch_dispatched += 1
                        await context.add_requests([build_request(next_task, restarted=restarted)])
                    else:
                        paused.append(next_task)
                else:
                    status = (
                        "truncated"
                        if (cursor and feed and not reached_cutoff and not _has_more_pages(page, cfg.max_posts_pages))
                        else "done"
                    )
                    writer.enqueue_state([(did, "posts", status, cursor, page, new_items, None, now)])
                    completed_tasks += 1
                    if monitor is not None:
                        monitor.update_stage_progress(completed_tasks, total_tasks)
                    await dispatch_next(context)

            @crawler.failed_request_handler
            async def on_failed(context: Any, error: Exception) -> None:
                nonlocal completed_tasks
                if monitor is not None:
                    monitor.record_request(status_code=None, latency_ms=0.0, failed=True)
                completed_tasks += 1
                if monitor is not None:
                    monitor.update_stage_progress(completed_tasks, total_tasks)
                await dispatch_next(context)

            initial: list[Request] = []
            seed_n = min(len(pending), window, budget)
            for _ in range(seed_n):
                t = pending.popleft()
                epoch_dispatched += 1
                initial.append(build_request(t))

            await crawler.run(initial)
            interrupted = not await rq.is_empty()
        await writer.flush()
        if interrupted:
            raise KeyboardInterrupt

        for t in reversed(paused):
            pending.appendleft(t)

        await _sync_monitor(writer, monitor)
        if pending or epoch > 1:
            msg = (
                f"Stage 3 epoch {epoch}: +{epoch_pages} feed pages, +{epoch_posts} posts "
                f"(accounts {completed_tasks}/{total_tasks}, paused={len(paused)}, remaining={len(pending)})"
            )
            logger.info(msg)
            if monitor is not None:
                monitor.add_event(msg)

    return total_pages, total_posts


async def run_experiment(cfg: CrawlConfig) -> dict[str, Any]:
    t0 = time.monotonic()
    started_at = utcnow()
    writer = DuckDBWriter(
        cfg.db_path,
        shards_dir=cfg.shards_dir,
        memory_limit=cfg.memory_limit,
        threads=cfg.db_threads,
    )
    monitor: ProgressMonitor | None = None
    final_status = "completed"
    try:
        meta = dict(await writer.query("SELECT key, value FROM crawl_meta"))
        budgets = {
            "days": cfg.days,
            "max_follows_pages": cfg.max_follows_pages,
            "max_posts_pages": cfg.max_posts_pages,
        }
        if meta:
            _validate_budget(meta.get("days"), cfg.days, "days", allow_expand=False)
            _validate_budget(
                meta.get("max_follows_pages"),
                cfg.max_follows_pages,
                "max_follows_pages",
                allow_expand=cfg.resume_truncated,
            )
            _validate_budget(
                meta.get("max_posts_pages"),
                cfg.max_posts_pages,
                "max_posts_pages",
                allow_expand=cfg.resume_truncated,
            )
            cutoff = _parse_iso(meta.get("cutoff_at"))
            window_end = _parse_iso(meta.get("window_end_at", meta.get("started_at")))
            if cutoff is None or window_end is None or window_end - cutoff != timedelta(days=cfg.days):
                raise ValueError("Cannot resume: missing or inconsistent observation window in crawl_meta")
            await writer.execute("DELETE FROM crawl_meta WHERE key IN ('finished_at', 'elapsed_seconds')")
        else:
            if (await writer.query("""
                SELECT EXISTS (FROM accounts) OR EXISTS (FROM v_follows)
                    OR EXISTS (FROM v_posts) OR EXISTS (FROM crawl_state)
            """))[0][0]:
                raise ValueError("Cannot resume: populated database has no observation window")
            window_end = started_at
            cutoff = window_end - timedelta(days=cfg.days)

        if cfg.status_port > 0 or cfg.shards_dir is not None:
            monitor = ProgressMonitor(
                cfg.db_path,
                shards_dir=cfg.shards_dir,
                target_accounts=cfg.target_accounts,
                status_host=cfg.status_host,
                status_port=cfg.status_port,
            )
            monitor.start()
            if monitor.url:
                logger.info("Live monitor running at %s (snapshot: %s)", monitor.url, monitor.progress_file)

        writer.enqueue_meta(
            {
                "started_at": started_at.isoformat(),
                "cutoff_at": cutoff.isoformat(),
                "window_end_at": window_end.isoformat(),
                "target_accounts": cfg.target_accounts,
                **budgets,
                "seeds": list(cfg.seeds),
            }
        )
        await writer.flush()
        await _sync_monitor(writer, monitor)

        # Stage 0: Seed profiles
        if cfg.seeds:
            if monitor is not None:
                monitor.set_stage("Stage 0: Seed profiles", detail=f"{len(cfg.seeds)} seeds", wave=0, reset_stage_timer=True)
            logger.info("Stage 0: fetching %d seed profiles", len(cfg.seeds))
            await _fetch_profiles(
                writer,
                cfg,
                list(cfg.seeds),
                stage_name="seed_profiles",
                mark_core=True,
                hop=0,
                score=999.0,
                monitor=monitor,
            )
            await _sync_monitor(writer, monitor)

        # Stage 1: Multi-wave affinity snowball until target_accounts core DIDs
        wave = int((await writer.query("SELECT COALESCE(MAX(hop), 0) FROM accounts WHERE is_core"))[0][0])
        while True:
            core_count = (await writer.query("SELECT COUNT(*) FROM accounts WHERE is_core"))[0][0]
            if core_count >= cfg.target_accounts:
                break

            unexpanded = await _load_pending_tasks(
                writer,
                task_type="follows",
                max_pages=cfg.max_follows_pages,
                resume_truncated=cfg.resume_truncated,
                retry_failed=cfg.retry_failed,
            )
            if unexpanded:
                msg = f"Stage 1 (wave {wave}): expanding follows for {len(unexpanded):,} core accounts (core={core_count:,}/{cfg.target_accounts:,})"
                logger.info(msg)
                if monitor is not None:
                    est_pages = sum(t.est_remaining_pages for t in unexpanded)
                    monitor.set_stage(
                        f"Stage 1: Snowball Wave {wave} (Follows)",
                        detail=f"{len(unexpanded):,} accounts",
                        wave=wave,
                        stage_done=0,
                        stage_total=len(unexpanded),
                        stage_pages_est=est_pages,
                        reset_stage_timer=True,
                    )
                    monitor.add_event(msg)
                total_w_pages, total_w_edges = await _fetch_graph(
                    writer,
                    cfg,
                    unexpanded,
                    edge_kind="follows",
                    max_pages=cfg.max_follows_pages,
                    stage_name=f"wave_{wave}_follows",
                    monitor=monitor,
                )
                done_msg = f"Stage 1 (wave {wave}): fetched {total_w_pages:,} pages, {total_w_edges:,} follow edges"
                logger.info(done_msg)
                if monitor is not None:
                    monitor.add_event(done_msg)

                if wave == 0 and _is_enabled(cfg.seed_followers_pages):
                    seed_tasks = [ResumeTask(did=t.did) for t in unexpanded]
                    fp, fe = await _fetch_graph(
                        writer,
                        cfg,
                        seed_tasks,
                        edge_kind="followers",
                        max_pages=cfg.seed_followers_pages,
                        stage_name="wave_0_seed_followers",
                        monitor=monitor,
                    )
                    logger.info("Stage 1 (wave 0): fetched %d pages, %d seed follower edges", fp, fe)

            needed = cfg.target_accounts - core_count
            promote_limit = min(needed, max(120, min(core_count * 2, 10_000)))
            candidate_pool_size = min(max(promote_limit * 2, 500), 15_000)
            if monitor is not None:
                monitor.set_stage(
                    f"Stage 1: Snowball Wave {wave} (Candidate Scoring)",
                    detail=f"selecting up to {candidate_pool_size:,} candidates",
                    wave=wave,
                )
            unprofiled_candidates = [
                r[0]
                for r in await writer.query(
                    """
                    WITH core AS MATERIALIZED (SELECT did FROM accounts WHERE is_core),
                    seed_followers AS MATERIALIZED (
                        SELECT DISTINCT follower_did, followee_did
                        FROM v_follows
                        WHERE source = 'followers'
                    ),
                    agg AS (
                        SELECT
                            f.followee_did AS did,
                            COUNT(DISTINCT f.follower_did) AS in_cnt,
                            COUNT(DISTINCT CASE WHEN sf.follower_did IS NOT NULL THEN f.follower_did END) AS m_cnt
                        FROM v_follows f
                        JOIN core c ON c.did = f.follower_did
                        LEFT JOIN seed_followers sf
                          ON sf.followee_did = f.follower_did
                         AND sf.follower_did = f.followee_did
                        WHERE f.followee_did NOT IN (SELECT did FROM core)
                        GROUP BY f.followee_did
                    )
                    SELECT agg.did
                    FROM agg
                    LEFT JOIN accounts a ON a.did = agg.did
                    WHERE a.profile_fetched_at IS NULL
                    ORDER BY (agg.in_cnt + 1.5 * agg.m_cnt) DESC
                    LIMIT ?
                    """,
                    [candidate_pool_size],
                )
            ]
            if unprofiled_candidates:
                if monitor is not None:
                    monitor.set_stage(
                        f"Stage 1: Snowball Wave {wave} (Profiles)",
                        detail=f"profiling {len(unprofiled_candidates):,} candidates",
                        wave=wave,
                    )
                n_prof = await _fetch_profiles(
                    writer,
                    cfg,
                    unprofiled_candidates,
                    stage_name=f"wave_{wave}_candidate_profiles",
                    monitor=monitor,
                )
                logger.info("Stage 1 (wave %d): profiled %d/%d top candidates", wave, n_prof, len(unprofiled_candidates))

            k_min = 2 if wave == 0 else 3
            promoted = await writer.query(
                """
                WITH core AS MATERIALIZED (SELECT did FROM accounts WHERE is_core),
                seed_followers AS MATERIALIZED (
                    SELECT DISTINCT follower_did, followee_did
                    FROM v_follows
                    WHERE source = 'followers'
                ),
                agg AS (
                    SELECT
                        f.followee_did AS did,
                        COUNT(DISTINCT f.follower_did) AS in_cnt,
                        COUNT(DISTINCT CASE WHEN sf.follower_did IS NOT NULL THEN f.follower_did END) AS m_cnt
                    FROM v_follows f
                    JOIN core c ON c.did = f.follower_did
                    LEFT JOIN seed_followers sf
                      ON sf.followee_did = f.follower_did
                     AND sf.follower_did = f.followee_did
                    WHERE f.followee_did NOT IN (SELECT did FROM core)
                    GROUP BY f.followee_did
                ),
                scored AS (
                    SELECT
                        a.did,
                        agg.in_cnt,
                        (agg.in_cnt + 1.5 * agg.m_cnt) / SQRT(GREATEST(COALESCE(a.followers_count, 20), 20)) AS score
                    FROM agg
                    JOIN accounts a ON a.did = agg.did
                    WHERE a.fetch_status = 'ok'
                      AND COALESCE(a.followers_count, 0) <= ?
                      AND COALESCE(a.follows_count, 0) > 0
                      AND agg.in_cnt >= ?
                )
                SELECT did, score
                FROM scored
                ORDER BY score DESC, in_cnt DESC
                LIMIT ?
                """,
                [cfg.max_followers_filter, k_min, promote_limit],
            )
            if not promoted and k_min > 1:
                promoted = await writer.query(
                    """
                    WITH core AS MATERIALIZED (SELECT did FROM accounts WHERE is_core),
                    in_core AS (
                        SELECT f.followee_did AS did, COUNT(DISTINCT f.follower_did) AS in_cnt
                        FROM v_follows f
                        JOIN core c ON c.did = f.follower_did
                        WHERE f.followee_did NOT IN (SELECT did FROM core)
                        GROUP BY f.followee_did
                    )
                    SELECT a.did, ic.in_cnt / SQRT(GREATEST(COALESCE(a.followers_count, 20), 20)) AS score
                    FROM in_core ic
                    JOIN accounts a ON a.did = ic.did
                    WHERE a.fetch_status = 'ok'
                      AND COALESCE(a.followers_count, 0) <= ?
                      AND COALESCE(a.follows_count, 0) > 0
                    ORDER BY score DESC
                    LIMIT ?
                    """,
                    [cfg.max_followers_filter, promote_limit],
                )
            if not promoted:
                raise RuntimeError(
                    f"No accounts promoted in wave {wave}; only {core_count}/{cfg.target_accounts} core accounts"
                )

            await writer.executemany(
                "UPDATE accounts SET is_core = TRUE, hop = ?, discovery_score = ? WHERE did = ?",
                [(wave + 1, float(score), did) for did, score in promoted],
            )
            p_msg = f"Stage 1 (wave {wave}): promoted {len(promoted):,} accounts to core (total={core_count + len(promoted):,})"
            logger.info(p_msg)
            if monitor is not None:
                monitor.add_event(p_msg)
            await _sync_monitor(writer, monitor)
            wave += 1

        # Stage 2: Graph closure (complete follows for all remaining/truncated core accounts)
        remaining_follows = await _load_pending_tasks(
            writer,
            task_type="follows",
            max_pages=cfg.max_follows_pages,
            resume_truncated=cfg.resume_truncated,
            retry_failed=cfg.retry_failed,
        )
        if remaining_follows:
            msg = f"Stage 2: graph closure follows for {len(remaining_follows):,} core accounts"
            logger.info(msg)
            if monitor is not None:
                est_pages = sum(t.est_remaining_pages for t in remaining_follows)
                monitor.set_stage(
                    "Stage 2: Graph Closure (Follows)",
                    detail=f"{len(remaining_follows):,} accounts",
                    wave=wave,
                    stage_done=0,
                    stage_total=len(remaining_follows),
                    stage_pages_est=est_pages,
                    reset_stage_timer=True,
                )
                monitor.add_event(msg)
            tot_p, tot_e = await _fetch_graph(
                writer,
                cfg,
                remaining_follows,
                edge_kind="follows",
                max_pages=cfg.max_follows_pages,
                stage_name="closure_follows",
                monitor=monitor,
            )
            done_msg = f"Stage 2: fetched {tot_p:,} pages, {tot_e:,} follow edges"
            logger.info(done_msg)
            if monitor is not None:
                monitor.add_event(done_msg)

        # Stage 3: Collect posts within observation window for all remaining/truncated core accounts
        if not cfg.skip_posts and _is_enabled(cfg.max_posts_pages):
            pending_posts = await _load_pending_tasks(
                writer,
                task_type="posts",
                max_pages=cfg.max_posts_pages,
                resume_truncated=cfg.resume_truncated,
                retry_failed=cfg.retry_failed,
            )
            if pending_posts:
                msg = f"Stage 3: fetching past {cfg.days} days posts for {len(pending_posts):,} core accounts"
                logger.info(msg)
                if monitor is not None:
                    monitor.set_stage(
                        f"Stage 3: Posts ({cfg.days}d window)",
                        detail=f"{len(pending_posts):,} accounts",
                        wave=wave,
                        stage_done=0,
                        stage_total=len(pending_posts),
                        reset_stage_timer=True,
                    )
                    monitor.add_event(msg)
                tot_pp, tot_pc = await _fetch_posts(
                    writer,
                    cfg,
                    pending_posts,
                    cutoff=cutoff,
                    window_end=window_end,
                    monitor=monitor,
                )
                done_msg = f"Stage 3: fetched {tot_pp:,} feed pages, stored {tot_pc:,} authored posts"
                logger.info(done_msg)
                if monitor is not None:
                    monitor.add_event(done_msg)

        await _sync_monitor(writer, monitor)
        core_n, prof_n = (
            await writer.query(
                "SELECT COUNT(*) FILTER (WHERE is_core), COUNT(*) FROM accounts"
            )
        )[0]
        total_edges, total_posts = await writer.fast_row_counts()
        internal_edges = (
            await writer.query(
                """
                WITH core AS MATERIALIZED (SELECT did FROM accounts WHERE is_core)
                SELECT COUNT(*)
                FROM v_follows f
                JOIN core c1 ON c1.did = f.follower_did
                JOIN core c2 ON c2.did = f.followee_did
                """
            )
        )[0][0]
        elapsed = round(time.monotonic() - t0, 2)
        writer.enqueue_meta(
            {
                "finished_at": utcnow().isoformat(),
                "elapsed_seconds": elapsed,
            }
        )
        await writer.flush()
        return {
            "db_path": str(cfg.db_path),
            "shards_dir": str(cfg.shards_dir) if cfg.shards_dir else None,
            "elapsed_seconds": elapsed,
            "core_accounts": core_n,
            "total_profiled_accounts": prof_n,
            "total_edges": total_edges,
            "internal_edges": internal_edges,
            "total_posts": total_posts,
        }
    except BaseException:
        final_status = "failed"
        raise
    finally:
        if monitor is not None:
            monitor.stop(final_status=final_status)
        await writer.close()
