import os, re, html, json, time, warnings
import urllib.request
import pandas as pd
from tqdm import tqdm
from typing import Iterable

from setting.mytype import PATHS
from .constant import FOLDER, FILES, FURRYCONS_URL, USER_AGENT, REQUEST_DELAY, EVENT_COLUMNS

def fetchFurryCons(
    dataPath: PATHS,
    years: Iterable[int] = (2025, 2026),
    refresh: bool = False,
    showProgress: bool = True
) -> pd.DataFrame:
    """
    Convention editions from the FurryCons.com yearly calendars, with dates, status, venue
    and venue coordinates (schema.org Event data on each event page).
    One row per edition, saved to Data/Fur_con/furrycons_events.csv and reused unless refresh=True.
    """
    saveDir = os.path.join(dataPath, FOLDER)
    os.makedirs(saveDir, exist_ok=True)
    FILE_CACHE = os.path.join(saveDir, FILES.events)
    years = sorted(set(years))

    # Read cache file if it covers the requested years
    if os.path.exists(FILE_CACHE) and not refresh:
        df = pd.read_csv(
            FILE_CACHE,
            encoding="utf-8-sig",
            dtype=str,
            keep_default_na=False
        )
        if set(years) <= set(df["calendar_year"].astype(int)):
            return df

    # Calendar tables: one row per edition
    events = {}
    for year in years:
        page = _get(f"{FURRYCONS_URL}/calendar/calendar.php?year={year}")
        for row in _parseCalendar(page):
            row["calendar_year"] = year
            events.setdefault(row["event_id"], row)

    # Event pages: dates, status and coordinates
    for eventId in tqdm(
        sorted(events),
        desc="FurryCons | event pages",
        disable=not showProgress
    ):
        events[eventId].update(
            _parseEvent(_get(events[eventId]["event_url"]))
        )

    df = pd.DataFrame(
        [events[eventId] for eventId in sorted(events)]
    ).reindex(columns=EVENT_COLUMNS)
    df.to_csv(FILE_CACHE, index=False, encoding="utf-8-sig")

    missing = df["latitude"].isna() | (df["latitude"] == "")
    if missing.any():
        warnings.warn(
            f"{missing.sum()} editions have no coordinates: "
            + "; ".join(df.loc[missing, "event_name"]),
            UserWarning,
            stacklevel=2
        )

    return pd.read_csv(FILE_CACHE, encoding="utf-8-sig", dtype=str, keep_default_na=False)

# Polite GET with retries
def _get(url: str, retries: int = 3) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                text = response.read().decode("utf-8", errors="replace")
            time.sleep(REQUEST_DELAY)
            return text
        except Exception:
            time.sleep(5 * (attempt + 1))

    raise RuntimeError(f"Failed to fetch {url}")

def _stripTags(s: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).replace("\xa0", " ").strip()

_ROW = re.compile(
    r'<tr[^>]*>\s*<td>\s*<a href="(/event/(\d+)/[^"]+)">(.*?)</a>(.*?)</td>\s*'
    r"<td>(.*?)</td>\s*<td>(.*?)</td>",
    re.S
)

def _parseCalendar(page: str) -> list[dict]:
    rows = []
    for href, eventId, name, note, dates, location in _ROW.findall(page):
        lines = [x.strip() for x in _stripTags(location).split("\n") if x.strip()]
        rows.append({
            "event_id": int(eventId),
            "event_url": FURRYCONS_URL + href,
            "event_name": _stripTags(name),
            "calendar_note": _stripTags(note), # e.g. "Cancelled"
            "dates_text": _stripTags(dates),
            "venue_text": lines[0] if len(lines) > 1 else "",
            "city_text": lines[-1] if lines else ""
        })

    return rows

def _parseEvent(page: str) -> dict:
    out = {}
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        try:
            data = json.loads(block, strict=False)
        except json.JSONDecodeError:
            continue
        if data.get("@type") != "Event":
            continue

        location = data.get("location") or {}
        geo = location.get("geo") or {}
        address = location.get("address") or {}
        out = {
            "start_date": data.get("startDate"),
            "end_date": data.get("endDate"),
            "event_status": (data.get("eventStatus") or "").rsplit("/", 1)[-1],
            "attendance_mode": (data.get("eventAttendanceMode") or "").rsplit("/", 1)[-1],
            "venue": location.get("name"),
            "locality": address.get("addressLocality"),
            "region": address.get("addressRegion"),
            "country": address.get("addressCountry"),
            "latitude": geo.get("latitude"),
            "longitude": geo.get("longitude")
        }
        break

    # Fallback: the Google Maps link on the page
    if not out.get("latitude"):
        match = re.search(r"google\.com/maps/place/(-?\d+\.\d+)\+(-?\d+\.\d+)", page)
        if match:
            out["latitude"], out["longitude"] = match.group(1), match.group(2)

    return out
