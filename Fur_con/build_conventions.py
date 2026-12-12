import os, re, csv, math, warnings, unicodedata
import pandas as pd
from datetime import date

from setting.mytype import PATHS, WINDOW
from .constant import FOLDER, FILES, SEP, YEAR_OPT, YEAR_REQ, TOKEN_ALT, SPECIAL_LETTERS

CODE_DIR = os.path.dirname(os.path.abspath(__file__))

def buildConventions(
    dataPath: PATHS,
    window: WINDOW,
    movedKm: float = 50
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Convention table (one row and one location per convention series) and the alias regex
    table used to find mentions in posts. Saved to Data/Fur_con/conventions.csv and
    Data/Fur_con/convention_aliases.csv.

    Location: the first non-cancelled edition starting inside the posts window; failing that,
    a cancelled one inside the window; failing that, the edition nearest the window.
    Conventions whose editions are more than movedKm apart are reported with a warning.

    Aliases: every convention name becomes a regex (spaces optional, optional year suffix,
    fur = furry, con = convention); Code/Fur_con/convention_aliases_manual.csv adds
    abbreviations and the rules for ambiguous names.
    """
    saveDir = os.path.join(dataPath, FOLDER)
    windowStart, windowEnd = (date.fromisoformat(d) for d in window)

    # Editions -> convention series
    series = {}
    for e in _readEvents(saveDir):
        name = _seriesName(e["event_name"])
        e["cancelled"] = (
            e["event_status"] == "EventCancelled"
            or e["calendar_note"].lower() == "cancelled"
        )
        e["start"] = date.fromisoformat(e["start_date"]) if e["start_date"] else None
        series.setdefault(
            _slug(name),
            {"name": name, "editions": []}
        )["editions"].append(e)

    def daysOutside(e: dict) -> int:
        if e["start"] is None:
            return 10**6
        if windowStart <= e["start"] <= windowEnd:
            return 0
        return min(
            abs((e["start"] - windowStart).days),
            abs((e["start"] - windowEnd).days)
        )

    # One location per series
    rows = []
    for conventionId, s in sorted(series.items()):
        editions = s["editions"]
        rep = min(
            editions,
            key=lambda e: (daysOutside(e) > 0, e["cancelled"], daysOutside(e), e["start"] or date.max)
        )
        coords = [
            (float(e["latitude"]), float(e["longitude"]))
            for e in editions if e["latitude"] and e["longitude"]
        ]
        inWindow = [e for e in editions if daysOutside(e) == 0]
        rows.append({
            "convention_id": conventionId,
            "name": s["name"],
            "rep_event_id": rep["event_id"],
            "rep_event_name": rep["event_name"],
            "rep_start_date": rep["start_date"],
            "rep_end_date": rep["end_date"],
            "rep_cancelled": int(rep["cancelled"]),
            "is_online": int(rep["attendance_mode"] == "OnlineEventAttendanceMode"),
            "venue": rep["venue"] or rep["venue_text"],
            "locality": rep["locality"],
            "region": rep["region"],
            "country": rep["country"],
            "city_text": rep["city_text"],
            "latitude": rep["latitude"],
            "longitude": rep["longitude"],
            "n_editions": len(editions),
            "n_editions_in_window": len(inWindow),
            "all_cancelled_in_window": int(bool(inWindow) and all(e["cancelled"] for e in inWindow)),
            "max_edition_shift_km": round(
                max((_haversineKm(a, b) for a in coords for b in coords), default=0.0), 1
            ),
            "exclude_reason": "",
            "event_ids": ";".join(sorted(e["event_id"] for e in editions))
        })

    # Manual rules
    rules = _readManual()
    known = {r["convention_id"] for r in rows}
    unknown = sorted({r["convention_id"] for r in rules} - known)
    if unknown:
        warnings.warn(
            "Manual rules for unknown convention_id: " + ", ".join(unknown),
            UserWarning,
            stacklevel=2
        )
    byAction = {}
    for r in rules:
        byAction.setdefault((r["convention_id"], r["action"]), []).append(r)
        # exclude: still matched, but left out of the analysis set
        if r["action"] == "exclude":
            for row in rows:
                if row["convention_id"] == r["convention_id"]:
                    row["exclude_reason"] = r["note"] or "excluded"

    # Aliases: (convention_id, pattern, source, sfw_only, note)
    aliases = []
    for row in rows:
        conventionId = row["convention_id"]
        if (conventionId, "disable") in byAction:
            pass
        elif (conventionId, "replace") in byAction:
            for r in byAction[(conventionId, "replace")]:
                aliases.append((conventionId, _expand(r["pattern"]), "manual_replace", 0, r["note"]))
        else:
            yearRequired = (conventionId, "require_year") in byAction
            aliases.append((
                conventionId,
                _namePattern(row["name"], yearRequired),
                "name_year_required" if yearRequired else "name",
                0, ""
            ))
        for r in byAction.get((conventionId, "add"), []):
            aliases.append((conventionId, _expand(r["pattern"]), "manual_add", 0, r["note"]))
        # add_sfw: only counted in posts without explicit sexual vocabulary
        for r in byAction.get((conventionId, "add_sfw"), []):
            aliases.append((conventionId, _expand(r["pattern"]), "manual_add_sfw", 1, r["note"]))

    # Longer (more specific) patterns first: mentions are found with leftmost-first alternation,
    # so "Heartland Howloween 2026" is claimed by Heartland Howloween, not by Howloween
    aliases.sort(key=lambda a: (-len(a[1]), a[0]))
    for a in aliases:
        re.compile(a[1], re.I) # Fail early on a bad pattern

    conventions = pd.DataFrame(rows)
    aliasTable = pd.DataFrame(
        aliases,
        columns=["convention_id", "pattern", "source", "sfw_only", "note"]
    )
    aliasTable.insert(0, "alias_id", range(len(aliasTable)))

    os.makedirs(saveDir, exist_ok=True)
    conventions.to_csv(os.path.join(saveDir, FILES.conventions), index=False, encoding="utf-8-sig")
    aliasTable.to_csv(os.path.join(saveDir, FILES.aliases), index=False, encoding="utf-8-sig")

    moved = conventions[conventions["max_edition_shift_km"] > movedKm]
    if not moved.empty:
        warnings.warn(
            f"{len(moved)} conventions have editions more than {movedKm} km apart "
            "(the edition inside the posts window is used): "
            + "; ".join(f"{r.name} ({r.max_edition_shift_km} km)" for r in moved.itertuples()),
            UserWarning,
            stacklevel=2
        )

    return conventions, aliasTable

# FurryCons editions + hand-added conventions, as string records
def _readEvents(saveDir: str) -> list[dict]:
    events = pd.read_csv(
        os.path.join(saveDir, FILES.events),
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False
    ).to_dict("records")

    extraFile = os.path.join(CODE_DIR, FILES.extra)
    if os.path.exists(extraFile):
        extra = pd.read_csv(extraFile, encoding="utf-8-sig", dtype=str, keep_default_na=False)
        extra = extra[extra["event_name"] != ""]
        for column in ("event_status", "calendar_note", "attendance_mode", "venue", "venue_text", "city_text"):
            if column not in extra:
                extra[column] = ""
        events += extra.to_dict("records")

    return events

# Hand-made alias rules; lines starting with "#" are comments
def _readManual() -> list[dict]:
    rules = []
    with open(os.path.join(CODE_DIR, FILES.manual), encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            conventionId = (row.get("convention_id") or "").strip()
            if not conventionId or conventionId.startswith("#"):
                continue
            rules.append({k: (v or "").strip() for k, v in row.items() if k})

    return rules

def _asciiFold(s: str) -> str:
    s = "".join(SPECIAL_LETTERS.get(c, c) for c in s)
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()

# "Anthrocon 2026" -> "Anthrocon"
def _seriesName(eventName: str) -> str:
    return re.sub(r"\s+(?:19|20)\d{2}\b.*$", "", eventName).strip()

# "It's Ruff Out" -> "its_ruff_out"
def _slug(name: str) -> str:
    name = re.sub(r"['’]", "", _asciiFold(name).lower())
    return re.sub(r"[^a-z0-9]+", "_", name).strip("_")

# Split on spaces/punctuation and CamelCase: "Midwest FurFest" -> midwest, fur, fest
def _nameTokens(name: str) -> list[str]:
    tokens = []
    for part in re.split(r"[^A-Za-z0-9]+", _asciiFold(name)):
        tokens += re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", part)

    return [t.lower() for t in tokens if t]

def _namePattern(name: str, yearRequired: bool = False) -> str:
    body = SEP.join(TOKEN_ALT.get(t, re.escape(t)) for t in _nameTokens(name))
    return rf"\b{body}{YEAR_REQ if yearRequired else YEAR_OPT}\b"

# Manual patterns use YR for a required year and Y for an optional one
def _expand(pattern: str) -> str:
    return pattern.replace("YR", r"(?:20)?2[4-7]").replace("Y)", r"(?:19|20)?\d{2})")

def _haversineKm(a: tuple[float, float], b: tuple[float, float]) -> float:
    (lat1, lon1), (lat2, lon2) = a, b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))
