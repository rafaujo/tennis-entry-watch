import io
import json
import re
import unicodedata
from email.utils import parsedate_to_datetime
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from time import sleep
from urllib.parse import quote, urlparse

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

from tennis_entry_watch.collectors.entry_snapshots import (
    merge_missing_alternate_history,
    merge_published_draw_history,
    predraw_snapshot_path,
    project_main_alternates_from_qualifying,
    snapshot_path,
    write_entry_snapshot,
)
from tennis_entry_watch.collectors.live_tennis_snapshot import (
    entry_lists_from_live_snapshot,
)
from tennis_entry_watch.collectors.qualifying import reproject_qualifying_queue
from tennis_entry_watch.collectors.wildcards import event_page_from_draw_url, parse_wikipedia_wildcards
from tennis_entry_watch.models import (
    Entry,
    EntryList,
    EntryStatus,
    Player,
    Source,
    SourceType,
    TournamentCatalog,
)
from tennis_entry_watch.normalize.players import stable_player_id


USER_AGENT = "TennisEntryWatch/0.1 (+https://github.com/rafaujo/tennis-entry-watch)"
US_OPEN_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
)
ATP_TOUR_CALENDAR_URL = "https://www.atptour.com/en/tournaments/"
ATP_CHALLENGER_CALENDAR_URL = (
    "https://www.atptour.com/en/atp-challenger-tour/calendar"
)
ATP_DRAW_URL = "https://www.protennislive.com/posting/{year}/{atp_id}/{draw}.pdf"
ATP_DRAW_LOOKAHEAD_DAYS = 56
CHALLENGER_DRAW_LOOKAHEAD_DAYS = 10
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
WIKIPEDIA_PAGE_URL = "https://en.wikipedia.org/wiki/{title}"
ATP_OVERVIEW_PATTERN = re.compile(
    r"/en/tournaments/(?P<slug>[^/?#]+)/(?P<atp_id>\d+)/overview",
    re.I,
)
MONTH_PATTERN = (
    r"January|February|March|April|May|June|July|August|September|October|November|December"
)
OFFICIAL_DATE_PATTERNS = (
    re.compile(
        rf"\b(?P<day>\d{{1,2}})\s+(?P<month>{MONTH_PATTERN})\s*-\s*"
        rf"\d{{1,2}}\s+(?:{MONTH_PATTERN})\s*,?\s*(?P<year>\d{{4}})\b"
    ),
    re.compile(
        rf"\b(?P<day>\d{{1,2}})\s*[-–—]\s*\d{{1,2}}\s+"
        rf"(?P<month>{MONTH_PATTERN})\s*,?\s*(?P<year>\d{{4}})\b"
    ),
    re.compile(
        rf"\bbetween\s+(?P<day>\d{{1,2}})\s+and\s+\d{{1,2}}\s+"
        rf"(?P<month>{MONTH_PATTERN})\s*,?\s*(?P<year>\d{{4}})\b",
        re.I,
    ),
)
MONTH_NUMBER = {
    month: number
    for number, month in enumerate(
        (
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ),
        1,
    )
}
DRAW_STATUS = {
    "Q": EntryStatus.Q,
    "WC": EntryStatus.WC,
    "LL": EntryStatus.LL,
    "PR": EntryStatus.PR,
    "SE": EntryStatus.SE,
    "JR": EntryStatus.JR,
    "JE": EntryStatus.JE,
    "ALT": EntryStatus.DA,
}


def _fold(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    return re.sub(r"[^a-z0-9]+", " ", value.encode("ascii", "ignore").decode().lower()).strip()


def _official_start_date(text: str) -> date | None:
    for pattern in OFFICIAL_DATE_PATTERNS:
        match = pattern.search(text)
        if match:
            return date(
                int(match.group("year")),
                MONTH_NUMBER[match.group("month")],
                int(match.group("day")),
            )
    return None


def parse_atp_tournament_links(page_html: str) -> list[dict]:
    """Extract official tournament IDs and dates from the ATP calendar page."""
    soup = BeautifulSoup(page_html, "html.parser")
    by_atp_id: dict[str, dict] = {}
    for link in soup.select('a[href*="/en/tournaments/"]'):
        href = link.get("href", "")
        match = ATP_OVERVIEW_PATTERN.search(href)
        if not match:
            continue
        text = " ".join(link.stripped_strings)
        start_date = _official_start_date(text)
        if not text or start_date is None:
            continue
        atp_id = match.group("atp_id")
        candidate = {
            "atp_id": atp_id,
            "slug": match.group("slug"),
            "text": text,
            "start_date": start_date,
        }
        if atp_id not in by_atp_id or len(text) > len(by_atp_id[atp_id]["text"]):
            by_atp_id[atp_id] = candidate
    return list(by_atp_id.values())


def _official_match_score(event, official: dict) -> int:
    tournament = event.tournament
    if abs((tournament.start_date - official["start_date"]).days) > 3:
        return 0
    text = _fold(official["text"])
    slug = _fold(official["slug"])
    name = _fold(tournament.name)
    city = _fold(tournament.location.city)
    aliases = {_fold(alias) for alias in event.schedule_aliases if _fold(alias)}
    score = 0
    if name and (name in text or name == slug):
        score = max(score, 100 + len(name))
    if city and (city in text or city == slug):
        score = max(score, 80 + len(city))
    for alias in aliases:
        if alias in text or alias == slug:
            score = max(score, 60 + len(alias))
    return score


def _discover_protennislive_draw_sources(
    page_html: str,
    catalog: TournamentCatalog,
    category_filter,
    today: date | None = None,
    lookahead_days: int = ATP_DRAW_LOOKAHEAD_DAYS,
) -> list[dict]:
    official_events = parse_atp_tournament_links(page_html)
    current_day = today or date.today()
    latest_start = current_day + timedelta(days=lookahead_days)
    used_atp_ids: set[str] = set()
    results: list[dict] = []
    for event in catalog.events:
        tournament = event.tournament
        if not category_filter(tournament.category):
            continue
        if tournament.end_date and tournament.end_date < current_day:
            continue
        if tournament.start_date > latest_start:
            continue
        candidates = sorted(
            (
                (_official_match_score(event, official), official)
                for official in official_events
                if official["atp_id"] not in used_atp_ids
            ),
            key=lambda item: item[0],
            reverse=True,
        )
        if not candidates or candidates[0][0] == 0:
            continue
        official = candidates[0][1]
        used_atp_ids.add(official["atp_id"])
        base = {
            "year": tournament.year,
            "atp_id": official["atp_id"],
        }
        results.append(
            {
                "tournament_id": tournament.tournament_id,
                "format": "protennislive_pdf",
                "main_url": ATP_DRAW_URL.format(draw="mds", **base),
                "qualifying_url": ATP_DRAW_URL.format(draw="qs", **base),
                "minimum_main_players": max(
                    16,
                    tournament.main_draw_size
                    - (8 if tournament.category.startswith("Challenger") else 16),
                ),
            }
        )
    return results


def discover_atp_draw_sources(
    page_html: str,
    catalog: TournamentCatalog,
    today: date | None = None,
    lookahead_days: int = ATP_DRAW_LOOKAHEAD_DAYS,
) -> list[dict]:
    """Build ProTennisLive PDF sources for current and upcoming ATP events."""
    return _discover_protennislive_draw_sources(
        page_html,
        catalog,
        lambda category: category == "Grand Slam"
        or bool(re.fullmatch(r"ATP (?:250|500|1000)", category)),
        today,
        lookahead_days,
    )


def discover_challenger_draw_sources(
    page_html: str,
    catalog: TournamentCatalog,
    today: date | None = None,
    lookahead_days: int = CHALLENGER_DRAW_LOOKAHEAD_DAYS,
) -> list[dict]:
    """Build official PDF sources for current and imminent Challengers."""
    return _discover_protennislive_draw_sources(
        page_html,
        catalog,
        lambda category: category.startswith("Challenger"),
        today,
        lookahead_days,
    )


def _wikipedia_challenger_title_score(event, title: str) -> int:
    folded_title = _fold(title)
    if str(event.tournament.year) not in title:
        return 0
    if "singles" not in folded_title or "doubles" in folded_title:
        return 0
    if "women s" in folded_title or "women" in folded_title:
        return 0
    values = [
        event.tournament.name,
        event.tournament.location.city,
        *event.schedule_aliases,
    ]
    score = 0
    generic = {"challenger", "open", "tennis", "cup", "international"}
    title_tokens = set(folded_title.split()) - generic
    for value in values:
        folded = _fold(value)
        if not folded:
            continue
        if folded in folded_title:
            score = max(score, 100 + len(folded))
            continue
        tokens = set(folded.split()) - generic
        overlap = len(tokens & title_tokens)
        if overlap >= min(2, len(tokens)):
            score = max(score, 40 + overlap * 10)
    return score


def discover_catalog_draw_sources(
    catalog: TournamentCatalog,
    session: requests.Session,
    today: date | None = None,
    lookahead_days: int = CHALLENGER_DRAW_LOOKAHEAD_DAYS,
) -> tuple[list[dict], list[str]]:
    """Follow each calendar event's exact singles page to its official PDFs."""
    current_day = today or date.today()
    latest_start = current_day + timedelta(days=lookahead_days)
    sources: list[dict] = []
    warnings: list[str] = []
    for event in catalog.events:
        tournament = event.tournament
        if not event.draw_page_url:
            continue
        if not (
            tournament.category.startswith("Challenger")
            or re.fullmatch(r"ATP (?:250|500|1000)", tournament.category)
        ):
            continue
        if (tournament.end_date or tournament.start_date) < current_day:
            continue
        if tournament.start_date > latest_start:
            continue
        try:
            response = session.get(
                event.draw_page_url,
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )
            response.raise_for_status()
            response.encoding = "utf-8"
            soup = BeautifulSoup(response.text, "html.parser")
            atp_ids: set[str] = set()
            for link in soup.select("a[href]"):
                url = urlparse(link["href"])
                if url.hostname not in {"protennislive.com", "www.protennislive.com"}:
                    continue
                match = re.fullmatch(
                    rf"/posting/{tournament.year}/(\d+)/(?:mds|qs)\.pdf",
                    url.path,
                    re.I,
                )
                if match:
                    atp_ids.add(match.group(1))
            if len(atp_ids) != 1:
                continue
            base = {"year": tournament.year, "atp_id": atp_ids.pop()}
            sources.append(
                {
                    "tournament_id": tournament.tournament_id,
                    "format": "protennislive_pdf",
                    "main_url": ATP_DRAW_URL.format(draw="mds", **base),
                    "qualifying_url": ATP_DRAW_URL.format(draw="qs", **base),
                    "minimum_main_players": max(
                        16,
                        tournament.main_draw_size
                        - (8 if tournament.category.startswith("Challenger") else 16),
                    ),
                }
            )
        except Exception as exc:
            warnings.append(f"{tournament.tournament_id}: calendar draw discovery failed ({exc})")
    return sources, warnings


def wikipedia_challenger_draw_titles(event, search_results: list[dict]) -> list[str]:
    candidates = sorted(
        (
            (
                _wikipedia_challenger_title_score(event, item.get("title") or ""),
                item.get("title") or "",
            )
            for item in search_results
        ),
        reverse=True,
    )
    return [title for score, title in candidates if score > 0]


def discover_wikipedia_challenger_draw_sources(
    catalog: TournamentCatalog,
    session: requests.Session,
    today: date | None = None,
    lookahead_days: int = CHALLENGER_DRAW_LOOKAHEAD_DAYS,
) -> tuple[list[dict], list[str]]:
    """Find published Challenger singles pages and match the exact event week."""
    current_day = today or date.today()
    latest_start = current_day + timedelta(days=lookahead_days)
    results: list[dict] = []
    warnings: list[str] = []
    for event in catalog.events:
        tournament = event.tournament
        if not tournament.category.startswith("Challenger"):
            continue
        if tournament.end_date and tournament.end_date < current_day:
            continue
        if tournament.start_date > latest_start:
            continue
        try:
            response = session.get(
                WIKIPEDIA_API_URL,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": f'"{tournament.year} {tournament.location.city}" tennis singles',
                    "srlimit": 10,
                    "format": "json",
                },
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )
            response.raise_for_status()
            search_results = response.json().get("query", {}).get("search", [])
            for title in wikipedia_challenger_draw_titles(event, search_results):
                main_title = re.sub(
                    r"\s+[–—-]\s+(?:Men's\s+)?Singles$",
                    "",
                    title,
                    flags=re.I,
                )
                main_page_url = WIKIPEDIA_PAGE_URL.format(
                    title=quote(main_title.replace(" ", "_"), safe="()_-'")
                )
                main_page = session.get(
                    main_page_url,
                    headers={"User-Agent": USER_AGENT},
                    timeout=30,
                )
                main_page.raise_for_status()
                article_start = _official_start_date(
                    BeautifulSoup(main_page.text, "html.parser").get_text(" ", strip=True)
                )
                if article_start is None or abs(
                    (article_start - tournament.start_date).days
                ) > 1:
                    continue
                results.append(
                    {
                        "tournament_id": tournament.tournament_id,
                        "format": "wikipedia_draw",
                        "main_url": WIKIPEDIA_PAGE_URL.format(
                            title=quote(title.replace(" ", "_"), safe="()_-'")
                        ),
                        "minimum_main_players": max(16, tournament.main_draw_size - 8),
                    }
                )
                break
        except Exception as exc:
            warnings.append(
                f"{tournament.tournament_id}: Wikipedia discovery failed ({exc})"
            )
    return results, warnings


class PlayerResolver:
    def __init__(self, live_snapshot: dict) -> None:
        records = [*live_snapshot.get("rankings", []), *live_snapshot.get("schedules", [])]
        self.records = {stable_player_id(item["name"]): item for item in records}

    def resolve(self, name: str, nationality: str | None = None) -> tuple[str, str | None, int | None]:
        cleaned = re.sub(r"\s*\(tennis\)\s*$", "", name, flags=re.I).strip()
        identifier = stable_player_id(cleaned)
        exact = self.records.get(identifier)
        if exact:
            return exact["name"], exact.get("nation") or nationality, exact.get("rank")

        tokens = _fold(cleaned).split()
        candidates = []
        if len(tokens) >= 2:
            first, last = tokens[0], tokens[-1]
            for item in self.records.values():
                candidate_folded = _fold(item["name"])
                candidate_tokens = candidate_folded.split()
                if not candidate_tokens or candidate_tokens[-1] != last:
                    continue
                if (
                    candidate_tokens[0].startswith(first)
                    or first.startswith(candidate_tokens[0])
                    or candidate_folded.endswith(_fold(cleaned))
                ):
                    candidates.append(item)
        if len(candidates) == 1:
            item = candidates[0]
            return item["name"], item.get("nation") or nationality, item.get("rank")
        return cleaned, nationality, None


def _source(url: str, source_type: SourceType, retrieved_at: datetime, collector: str) -> Source:
    return Source(url=url, retrieved_at=retrieved_at, source_type=source_type, collector=collector)


def parse_official_main_draw_wildcards(page_html: str) -> list[str]:
    """Extract announced main-draw wild cards from an official news article."""
    soup = BeautifulSoup(page_html, "html.parser")
    headings = soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p"])
    for heading in headings:
        heading_text = heading.get_text(" ", strip=True)
        if not re.search(r"\bmain draw wild cards?\b", heading_text, re.I):
            continue
        names: list[str] = []
        for element in heading.find_all_next(
            ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li"]
        ):
            if element.name != "li":
                if names and re.search(
                    r"\b(?:main draw|qualifying tournament)?\s*wild cards?\b",
                    element.get_text(" ", strip=True),
                    re.I,
                ):
                    break
                continue
            candidate = element.get_text(" ", strip=True).split(",", 1)[0].strip()
            if not candidate or re.search(r"\bto be announced\b", candidate, re.I):
                continue
            if candidate not in names:
                names.append(candidate)
        if names:
            return names
    return []


def _entry(
    resolver: PlayerResolver,
    name: str,
    status: EntryStatus,
    source: Source,
    nationality: str | None = None,
    seed: int | None = None,
    previous_status: EntryStatus | None = None,
) -> Entry:
    resolved_name, nation, rank = resolver.resolve(name, nationality)
    return Entry(
        player=Player(player_id=stable_player_id(resolved_name), name=resolved_name, nationality=nation),
        status=status,
        current_rank=rank,
        seed=seed,
        previous_status=previous_status,
        source=source,
    )


def apply_main_draw_wildcards(
    entry_list: EntryList,
    wildcards: list[Entry],
    snapshot_at: datetime,
) -> EntryList:
    """Overlay an official wild-card announcement on the latest entry snapshot."""
    entries = _overlay_wildcards(entry_list.entries, wildcards)
    return entry_list.model_copy(
        update={"snapshot_at": snapshot_at, "entries": entries}
    )


def apply_qualifying_wildcards(
    entry_list: EntryList, wildcards: list[Entry], snapshot_at: datetime,
) -> EntryList:
    return entry_list.model_copy(update={
        "snapshot_at": snapshot_at,
        "qualifying_entries": _overlay_wildcards(entry_list.qualifying_entries, wildcards),
    })


def _overlay_wildcards(pool: list[Entry], wildcards: list[Entry]) -> list[Entry]:
    entries = list(pool)
    positions = {entry.player.player_id: index for index, entry in enumerate(entries)}
    for wildcard in wildcards:
        index = positions.get(wildcard.player.player_id)
        if index is None:
            positions[wildcard.player.player_id] = len(entries)
            entries.append(wildcard)
            continue
        existing = entries[index]
        if existing.status == EntryStatus.OUT:
            continue
        if (
            existing.status in {EntryStatus.WC, EntryStatus.PR, EntryStatus.JR, EntryStatus.JE}
            and existing.source.source_type in {SourceType.ATP_OFFICIAL, SourceType.TOURNAMENT_OFFICIAL}
            and wildcard.source.source_type not in {SourceType.ATP_OFFICIAL, SourceType.TOURNAMENT_OFFICIAL}
        ):
            continue
        previous_status = (
            existing.status
            if existing.status in {EntryStatus.ALT, EntryStatus.QALT}
            else existing.previous_status
        )
        entries[index] = existing.model_copy(
            update={
                "status": EntryStatus.WC,
                "alternate_position": None,
                "previous_status": previous_status,
                "source": wildcard.source,
            }
        )
    return entries


def _is_unfilled_draw_place(value: str) -> bool:
    value = re.sub(r"^(?:Q|WC|LL)\s+", "", value.strip(), flags=re.I)
    return bool(re.fullmatch(
        r"(?:BYE|QUALIFIER(?:\s*[/\-]\s*(?:LUCKY LOSER|LL))?(?:\s+\d+)?|"
        r"LUCKY LOSER(?:\s+\d+)?|TBA|TBD|TO BE (?:ANNOUNCED|DETERMINED)|Q\d*)",
        value, re.I,
    ))


def _atp_text_names(
    text: str, section_label: str,
) -> list[tuple[str, EntryStatus, str | None, int | None, EntryStatus | None]]:
    results: list[tuple[str, EntryStatus, str | None, int | None, EntryStatus | None]] = []
    seen_positions = {}
    in_draw = False
    for line in text.splitlines():
        if section_label in line:
            in_draw = True
            continue
        if in_draw and re.search(r"Round of \d+|Qualifying Round 1", line):
            if results:
                in_draw = False
                continue
        if not in_draw:
            continue
        raw_row = re.match(r"^\s*\d{1,3}\s+(.+?)\s*$", line)
        if raw_row and _is_unfilled_draw_place(raw_row.group(1)):
            # Check before extracting the country: uppercase QUALIFIER/TBA must
            # not be split into a bogus player name plus a three-letter nation.
            continue
        match = re.match(r"^\s*(\d{1,3})\s*(.*?)([A-Z]{3})\s*$", line)
        nation = None
        if not match:
            match = re.match(r"^\s*(\d{1,3})\s+(.+?)\s*$", line)
        if not match:
            continue
        rest = match.group(2).strip()
        if match.lastindex == 3:
            nation = match.group(3)
        if rest.casefold() == "bye":
            continue
        seed = None
        seeded = re.match(r"^(\d+)(?:/([A-Za-z]+))?\s+(.+)$", rest)
        status_token = None
        if seeded:
            seed = int(seeded.group(1))
            status_token = seeded.group(2)
            rest = seeded.group(3)
        prefixed = re.match(r"^(WC|Q|LL|PR|SE|Alt|JR|JE)(?=\s|\d)\s*(\d+)?\s+(.+)$", rest, re.I)
        if prefixed:
            status_token = prefixed.group(1)
            if prefixed.group(2):
                seed = int(prefixed.group(2))
            rest = prefixed.group(3)
        if _is_unfilled_draw_place(rest):
            # These are unfilled draw places, not players named 'Qualifier'.
            continue
        if "," in rest:
            surname, given = (part.strip(" …") for part in rest.split(",", 1))
            name = f"{given} {surname}".strip()
        else:
            name = rest.strip(" …")
        status = DRAW_STATUS.get((status_token or "").upper(), EntryStatus.DA)
        previous_status = EntryStatus.ALT if (status_token or "").upper() == "ALT" else None
        row = (name, status, nation, seed, previous_status)
        position = int(match.group(1))
        if position in seen_positions:
            if seen_positions[position] != row:
                raise ValueError(f"conflicting players at draw position {position}")
            continue
        seen_positions[position] = row
        results.append(row)
    return results


def _pdf_names(pdf_bytes: bytes, section_label: str):
    text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_bytes)).pages)
    return _atp_text_names(text, section_label)


def _us_open_text_names(
    text: str,
) -> list[tuple[str, EntryStatus, str | None, int | None]]:
    results: list[tuple[str, EntryStatus, str | None, int | None]] = []
    seen_positions: set[int] = set()
    pattern = re.compile(
        r"^\s*(?:\[(?P<seed>\d+)\])?(?:\((?P<marker>[^)]+)\))?"
        r"(?P<position>\d+)\.(?P<name>.+?)\s*$"
    )
    for line in text.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        position = int(match.group("position"))
        if position in seen_positions:
            continue
        rest = match.group("name").strip()
        if "QUALIFIER/LUCKY LOSER" in rest.upper():
            continue
        nation_match = re.search(r"\s([A-Z]{3})$", rest)
        nation = nation_match.group(1) if nation_match else None
        if nation_match:
            rest = rest[: nation_match.start()].strip()
        if "," in rest:
            surname, given = (part.strip() for part in rest.split(",", 1))
            name = f"{given} {surname}".strip()
        else:
            name = rest
        marker = (match.group("marker") or "").upper()
        status = EntryStatus.WC if marker in {"W", "WC"} else EntryStatus.DA
        seed = int(match.group("seed")) if match.group("seed") else None
        results.append((name, status, nation, seed))
        seen_positions.add(position)
    return results


def _us_open_pdf_names(
    pdf_bytes: bytes,
) -> list[tuple[str, EntryStatus, str | None, int | None]]:
    """Parse the official US Open draw PDFs, whose layout differs from ATP PDFs."""
    text = "\n".join(
        page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_bytes)).pages
    )
    return _us_open_text_names(text)


def _fetch_draw_pdf(session: requests.Session, url: str):
    """Retry transient PDF failures without repeatedly hitting a rate limit."""
    for attempt in range(3):
        response = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=45)
        if getattr(response, "status_code", 200) in {429, 500, 502, 503, 504} and attempt < 2:
            retry_after = getattr(response, "headers", {}).get("Retry-After")
            delay = 2 ** (attempt + 1)
            if retry_after:
                try:
                    delay = float(retry_after)
                except ValueError:
                    try:
                        delay = (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds()
                    except (TypeError, ValueError):
                        pass
            if delay > 30:
                response.raise_for_status()
            sleep(max(1, delay))
            continue
        response.raise_for_status()
        return response
    raise RuntimeError(f"could not retrieve draw PDF: {url}")


def collect_protennislive_draw(
    main_url: str,
    qualifying_url: str | None,
    resolver: PlayerResolver,
    retrieved_at: datetime,
    session: requests.Session,
) -> tuple[list[Entry], list[Entry]]:
    main_response = _fetch_draw_pdf(session, main_url)
    main_source = _source(main_url, SourceType.ATP_OFFICIAL, retrieved_at, "protennislive_pdf_draw")
    main = [
        _entry(resolver, name, status, main_source, nation, seed, previous_status)
        for name, status, nation, seed, previous_status in _pdf_names(main_response.content, "Main Draw Singles")
    ]
    qualifying: list[Entry] = []
    if qualifying_url:
        q_response = _fetch_draw_pdf(session, qualifying_url)
        q_source = _source(qualifying_url, SourceType.ATP_OFFICIAL, retrieved_at, "protennislive_pdf_draw")
        qualifying = [
            _entry(
                resolver,
                name,
                EntryStatus.WC if status == EntryStatus.WC else EntryStatus.QDA,
                q_source,
                nation,
                seed,
                EntryStatus.QALT if previous_status == EntryStatus.ALT else None,
            )
            for name, status, nation, seed, previous_status in _pdf_names(
                q_response.content, "Qualifying Singles"
            )
        ]
    return main, qualifying


def collect_us_open_draw(
    main_url: str,
    qualifying_url: str | None,
    resolver: PlayerResolver,
    retrieved_at: datetime,
    session: requests.Session,
) -> tuple[list[Entry], list[Entry]]:
    def fetch(url: str):
        last_error: Exception | None = None
        draw_code = "mq" if "_MQ_" in url else "ms"
        for attempt, timeout in enumerate((45, 90), 1):
            try:
                response = session.get(
                    url,
                    params={
                        "download": (
                            f"{int(retrieved_at.timestamp())}-{draw_code}-{attempt}"
                        )
                    },
                    headers={"User-Agent": US_OPEN_USER_AGENT},
                    timeout=timeout,
                )
                response.raise_for_status()
                return response
            except Exception as exc:
                last_error = exc
        raise last_error or RuntimeError(f"could not download {url}")

    main_response = fetch(main_url)
    main_source = _source(
        main_url,
        SourceType.TOURNAMENT_OFFICIAL,
        retrieved_at,
        "us_open_official_pdf_draw",
    )
    main = [
        _entry(resolver, name, status, main_source, nation, seed)
        for name, status, nation, seed in _us_open_pdf_names(main_response.content)
    ]
    qualifying: list[Entry] = []
    if qualifying_url:
        q_response = fetch(qualifying_url)
        q_source = _source(
            qualifying_url,
            SourceType.TOURNAMENT_OFFICIAL,
            retrieved_at,
            "us_open_official_pdf_draw",
        )
        qualifying = [
            _entry(
                resolver,
                name,
                EntryStatus.WC if status == EntryStatus.WC else EntryStatus.QDA,
                q_source,
                nation,
                seed,
            )
            for name, status, nation, seed in _us_open_pdf_names(q_response.content)
        ]
    return main, qualifying


def _wiki_player_cell(td) -> tuple[str, str | None] | None:
    if not td.select_one("span.flagicon"):
        return None
    country_link = td.select_one("span.flagicon a[title]")
    player_link = next(
        (link for link in td.select("a[title]") if link is not country_link and link.get_text(" ", strip=True)),
        None,
    )
    if player_link:
        name = player_link.get("title") or player_link.get_text(" ", strip=True)
    else:
        clone = BeautifulSoup(str(td), "html.parser")
        for flag in clone.select("span.flagicon"):
            flag.decompose()
        name = clone.get_text(" ", strip=True)
    name = re.sub(r"^\d+(?:/\w+)?\s+", "", name).strip()
    if not name or re.fullmatch(r"\d+", name):
        return None
    return name, country_link.get("title") if country_link else None


def collect_wikipedia_draw(
    url: str,
    resolver: PlayerResolver,
    retrieved_at: datetime,
    session: requests.Session,
) -> list[Entry]:
    response = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=45)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    source = _source(url, SourceType.TRUSTED_SECONDARY, retrieved_at, "wikipedia_published_draw")
    by_player: dict[str, Entry] = {}
    draw_tables = [table for table in soup.select("table") if table.get_text(" ", strip=True).startswith("First round")]
    for table in draw_tables:
        for row in table.select("tr"):
            cells = row.find_all("td", recursive=False)
            if len(cells) < 3:
                continue
            # Wikipedia's draw tables repeat players in later-round columns.
            # Reading only the first-round player column avoids duplicates whose
            # later-round labels are abbreviated (for example "L Xiao" versus
            # "Xiao Linang").
            td = cells[2]
            parsed = _wiki_player_cell(td)
            if not parsed:
                continue
            raw_name, _country = parsed
            previous = td.find_previous_sibling("td")
            marker = previous.get_text(" ", strip=True).upper() if previous else ""
            marker = marker.split("/")[-1]
            status = DRAW_STATUS.get(marker, EntryStatus.DA)
            entry = _entry(resolver, raw_name, status, source)
            existing = by_player.get(entry.player.player_id)
            if existing is None or (existing.status == EntryStatus.DA and status != EntryStatus.DA):
                by_player[entry.player.player_id] = entry
    return list(by_player.values())


def collect_configured_draws(
    config_path: Path,
    catalog: TournamentCatalog,
    live_snapshot: dict,
    output_root: Path,
    session: requests.Session | None = None,
    as_of: date | None = None,
) -> tuple[int, list[str]]:
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    events = {event.tournament.tournament_id: event.tournament for event in catalog.events}
    resolver = PlayerResolver(live_snapshot)
    retrieved_at = datetime.now(timezone.utc)
    client = session or requests.Session()
    current_day = as_of or date.today()
    live_history_by_id = {
        entry_list.tournament.tournament_id: entry_list
        for entry_list in entry_lists_from_live_snapshot(
            live_snapshot,
            catalog,
            current_day,
        )
    }
    updated = 0
    warnings: list[str] = []
    discovered_atp: list[dict] = []
    discovered_challengers: list[dict] = []
    discovered_wikipedia: list[dict] = []
    discovered_catalog, catalog_warnings = discover_catalog_draw_sources(
        catalog, client, today=current_day
    )
    warnings.extend(catalog_warnings)
    catalog_draw_ids = {item["tournament_id"] for item in discovered_catalog}
    try:
        calendar_response = client.get(
            ATP_TOUR_CALENDAR_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=45,
        )
        calendar_response.raise_for_status()
        discovered_atp = discover_atp_draw_sources(
            calendar_response.text,
            catalog,
            today=current_day,
        )
        if not discovered_atp:
            raise ValueError("no current or upcoming tournament IDs found")
    except Exception as exc:
        warnings.append(f"ATP draw-source discovery: {exc}")

    try:
        challenger_response = client.get(
            ATP_CHALLENGER_CALENDAR_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=45,
        )
        challenger_response.raise_for_status()
        discovered_challengers = discover_challenger_draw_sources(
            challenger_response.text,
            catalog,
            today=current_day,
        )
    except Exception as exc:
        warnings.append(f"Challenger draw-source discovery: {exc}")

    wikipedia_warnings: list[str] = []
    try:
        discovered_wikipedia, wikipedia_warnings = (
            discover_wikipedia_challenger_draw_sources(
                catalog.model_copy(
                    update={
                        "events": [
                            event for event in catalog.events
                            if event.tournament.tournament_id not in catalog_draw_ids
                        ]
                    }
                ),
                client,
                today=current_day,
            )
        )
    except Exception as exc:
        warnings.append(f"Challenger Wikipedia discovery: {exc}")
    warnings.extend(wikipedia_warnings)

    items_by_tournament = {
        item["tournament_id"]: item for item in discovered_wikipedia
    }
    items_by_tournament.update(
        {item["tournament_id"]: item for item in discovered_catalog}
    )
    items_by_tournament.update(
        {item["tournament_id"]: item for item in discovered_atp}
    )
    items_by_tournament.update(
        {item["tournament_id"]: item for item in discovered_challengers}
    )
    items_by_tournament.update(
        {item["tournament_id"]: item for item in config.get("events", [])}
    )
    for item in items_by_tournament.values():
        tournament_id = item["tournament_id"]
        tournament = events.get(tournament_id)
        if tournament is None:
            warnings.append(f"{tournament_id}: not found in catalog")
            continue
        if tournament.end_date and tournament.end_date < current_day:
            continue
        try:
            if item["format"] == "protennislive_pdf":
                main, qualifying = collect_protennislive_draw(
                    item["main_url"], item.get("qualifying_url"), resolver, retrieved_at, client
                )
            elif item["format"] == "us_open_pdf":
                main, qualifying = collect_us_open_draw(
                    item["main_url"],
                    item.get("qualifying_url"),
                    resolver,
                    retrieved_at,
                    client,
                )
            elif item["format"] == "wikipedia_draw":
                main = collect_wikipedia_draw(item["main_url"], resolver, retrieved_at, client)
                qualifying = []
            else:
                raise ValueError(f"unsupported draw format {item['format']!r}")
            if len(main) < item.get("minimum_main_players", 16):
                raise ValueError(f"only {len(main)} main-draw players parsed")
            if (
                item["format"] == "wikipedia_draw"
                and tournament.main_draw_size
                and len(main) > tournament.main_draw_size
            ):
                raise ValueError(
                    f"{len(main)} main-draw players parsed exceeds the configured "
                    f"size {tournament.main_draw_size}"
                )
            existing_path = snapshot_path(output_root, tournament_id)
            existing = (
                EntryList.model_validate_json(
                    existing_path.read_text(encoding="utf-8-sig")
                )
                if existing_path.exists()
                else None
            )
            predraw_path = predraw_snapshot_path(output_root, tournament_id)
            predraw = (
                EntryList.model_validate_json(
                    predraw_path.read_text(encoding="utf-8-sig")
                )
                if predraw_path.exists()
                else None
            )
            if not qualifying and existing is not None:
                qualifying = existing.qualifying_entries
            tournament = tournament.model_copy(
                update={
                    "draw_published": True,
                    "draw_url": item["main_url"],
                    "qualifying_list_published": bool(qualifying),
                }
            )
            published = EntryList(
                tournament=tournament,
                snapshot_at=retrieved_at,
                entries=main,
                qualifying_entries=qualifying,
            )
            if existing is not None:
                published = merge_published_draw_history(published, existing)
            if predraw is not None:
                published = merge_published_draw_history(published, predraw)
            live_history = live_history_by_id.get(tournament_id)
            if live_history is not None:
                published = merge_missing_alternate_history(
                    published,
                    live_history,
                )
            published = project_main_alternates_from_qualifying(published)
            if write_entry_snapshot(published, output_root):
                updated += 1
        except Exception as exc:
            warnings.append(f"{tournament_id}: {exc}")

    # Opportunistic secondary coverage before an official draw exists. Exact
    # calendar association and a short window prevent same-city/year collisions.
    for event in catalog.events:
        tournament = event.tournament
        if not current_day <= tournament.start_date <= current_day + timedelta(days=10):
            continue
        page_url = event.event_page_url or event_page_from_draw_url(event.draw_page_url, tournament.year)
        existing_path = snapshot_path(output_root, tournament.tournament_id)
        if not page_url or not existing_path.exists():
            continue
        existing = EntryList.model_validate_json(existing_path.read_text(encoding="utf-8-sig"))
        if existing.tournament.draw_published:
            continue
        try:
            response = client.get(page_url, headers={"User-Agent": USER_AGENT}, timeout=45)
            response.raise_for_status()
            main_names, qualifying_names = parse_wikipedia_wildcards(response.text)
            if not main_names and not qualifying_names:
                continue
            source = _source(page_url, SourceType.TRUSTED_SECONDARY, retrieved_at, "wikipedia_wildcard_announcement")
            overlaid = apply_main_draw_wildcards(existing, [
                _entry(resolver, name, EntryStatus.WC, source) for name in main_names
            ], retrieved_at)
            overlaid = apply_qualifying_wildcards(overlaid, [
                _entry(resolver, name, EntryStatus.WC, source) for name in qualifying_names
            ], retrieved_at)
            if write_entry_snapshot(reproject_qualifying_queue(overlaid), output_root):
                updated += 1
        except Exception as exc:
            warnings.append(f"{tournament.tournament_id} wildcard discovery: {exc}")

    for item in [*config.get("events", []), *config.get("wildcard_announcements", [])]:
        wildcard_url = item.get("wildcard_url")
        if not wildcard_url:
            continue
        tournament_id = item["tournament_id"]
        tournament = events.get(tournament_id)
        if tournament is None or (tournament.end_date and tournament.end_date < current_day):
            continue
        existing_path = snapshot_path(output_root, tournament_id)
        if existing_path.exists():
            existing = EntryList.model_validate_json(
                existing_path.read_text(encoding="utf-8-sig")
            )
            if existing.tournament.draw_published:
                continue
        minimum = item.get("minimum_main_wildcards", 0 if item.get("qualifying_wildcards") else 1)
        fallback_names = item.get("main_wildcards", [])
        names: list[str] = []
        page_error: Exception | None = None
        try:
            response = client.get(
                wildcard_url,
                headers={"User-Agent": USER_AGENT},
                timeout=45,
            )
            response.raise_for_status()
            names = parse_official_main_draw_wildcards(response.text)
            # Configured names were checked against this official announcement;
            # do not infer a WC merely from a generic participation announcement.
            if not names and fallback_names and all(
                _fold(name) in _fold(BeautifulSoup(response.text, "html.parser").get_text(" ", strip=True))
                for name in fallback_names
            ):
                names = fallback_names
            if len(names) < minimum:
                raise ValueError(
                    f"only {len(names)} announced main-draw wild cards parsed"
                )
        except Exception as exc:
            page_error = exc

        if page_error is not None:
            if len(fallback_names) < minimum:
                warnings.append(f"{tournament_id} wild cards: {page_error}")
                continue
            names = fallback_names
            warnings.append(
                f"{tournament_id} wild cards: configured fallback used ({page_error})"
            )

        try:
            if not existing_path.exists():
                raise ValueError("no entry snapshot available for wild-card overlay")
            existing = EntryList.model_validate_json(
                existing_path.read_text(encoding="utf-8-sig")
            )
            source = _source(
                wildcard_url,
                SourceType.TOURNAMENT_OFFICIAL,
                retrieved_at,
                "official_wildcard_announcement",
            )
            wildcards = [
                _entry(resolver, name, EntryStatus.WC, source)
                for name in names
            ]
            overlaid = apply_main_draw_wildcards(existing, wildcards, retrieved_at)
            overlaid = apply_qualifying_wildcards(overlaid, [
                _entry(resolver, name, EntryStatus.WC, source)
                for name in item.get("qualifying_wildcards", [])
            ], retrieved_at)
            overlaid = reproject_qualifying_queue(overlaid)
            if write_entry_snapshot(overlaid, output_root):
                updated += 1
        except Exception as exc:
            warnings.append(f"{tournament_id} wild cards: {exc}")
    return updated, warnings
