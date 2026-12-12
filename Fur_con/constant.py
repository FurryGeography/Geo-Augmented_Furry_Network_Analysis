from dataclasses import dataclass

# Output folder inside the data path
FOLDER = "Fur_con"

@dataclass(frozen=True)
class __FILES:
    events: str = "furrycons_events.csv"            # Data/Fur_con: one row per edition
    conventions: str = "conventions.csv"            # Data/Fur_con: one row per convention series
    aliases: str = "convention_aliases.csv"         # Data/Fur_con: final alias regexes
    manual: str = "convention_aliases_manual.csv"   # Code/Fur_con: hand-made alias rules
    extra: str = "conventions_extra.csv"            # Code/Fur_con: conventions FurryCons does not list
FILES = __FILES()

# FurryCons.com
FURRYCONS_URL = "https://furrycons.com"
USER_AGENT = "Mozilla/5.0 (academic research; convention location table)"
REQUEST_DELAY = 0.7 # Seconds between requests

EVENT_COLUMNS = [
    "event_id", "event_name", "calendar_year", "start_date", "end_date", "event_status",
    "calendar_note", "attendance_mode", "venue", "locality", "region", "country",
    "latitude", "longitude", "venue_text", "city_text", "dates_text", "event_url"
]

# Alias regex pieces
SEP = r"[\s_\-'.&!:]*"                       # Optional separator between name tokens: "Fur Fest", "furfest", "fur-fest"
YEAR_OPT = r"(?:[\s_'-]*(?:19|20)?\d{2})?"   # Optional year suffix: "Anthrocon 2026", "#anthrocon26"
YEAR_REQ = r"[\s_'-]*(?:20)?2[4-7]"          # Required year suffix for ambiguous names

# Name tokens that are written either way: "Las Vegas Furry Convention" = "Las Vegas Fur Con"
TOKEN_ALT = {
    "fur": "fur(?:ry)?",
    "furry": "fur(?:ry)?",
    "con": "con(?:vention)?",
    "and": "(?:and|&)?"
}

# Letters NFKD does not reduce to ASCII
SPECIAL_LETTERS = {
    "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "ß": "ss",
    "æ": "ae", "Æ": "AE", "đ": "d", "Đ": "D"
}
