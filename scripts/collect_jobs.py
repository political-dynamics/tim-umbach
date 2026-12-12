#!/usr/bin/env python3
"""Collect, normalize, score, and salary-estimate Hamburg job postings.

The collector deliberately avoids scraping Google result pages. It visits a
small allowlist of official company career pages at low frequency, respects
robots.txt, and falls back to the dated prototype snapshot when necessary.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from ba_jobs import search_once_daily as search_ba_jobs
from brave_search import (
    bootstrap_queries,
    company_owns_url,
    contains_term,
    is_company_application_url,
    search_once_daily,
)
from experimentation_jobs import search_once_daily as search_experimentation_jobs


ROOT = Path(__file__).resolve().parents[1]
PROFILE_PATH = ROOT / "config" / "profile.json"
SOURCES_PATH = ROOT / "config" / "sources.json"
DISCOVERY_PATH = ROOT / "config" / "discovery.json"
SEED_PATH = ROOT / "data" / "seed_jobs.json"
OUTPUT_PATH = ROOT / "data" / "jobs.json"
COMPANY_LOCATIONS_PATH = ROOT / "data" / "company_locations.json"

ENTGELTATLAS_YEAR = 2025
ENTGELTATLAS_DATA_SCIENTIST_MONTHLY = 6432
ENTGELTATLAS_URL = (
    "https://web.arbeitsagentur.de/entgeltatlas/beruf/129987?alter=3&region=5"
)
PUBLISHED_SALARY_MIN_COMPARABLE = 3

SALARY_BENCHMARKS = {
    "data_science": ENTGELTATLAS_DATA_SCIENTIST_MONTHLY * 12,
    "data_analytics": 77364,
    "analytics_engineering": 79000,
    "data_engineering": 82000,
    "product_analytics": 78000,
    "business_analytics": 72000,
    "consulting": 72000,
    "economics": 70000,
    "other": 70000,
}

LEVEL_FACTORS = {
    "student": 0.45,
    "intern": 0.42,
    "junior": 0.76,
    "experienced": 1.00,
    "mid": 1.00,
    "senior": 1.12,
    "staff": 1.24,
    "lead": 1.20,
    "manager": 1.18,
}

GAP_KEYWORDS = {
    "AWS": ["aws", "amazon web services"],
    "dbt": ["dbt"],
    "Dagster": ["dagster"],
    "Airflow": ["airflow"],
    "Terraform": ["terraform"],
    "Kubernetes": ["kubernetes"],
    "PyTorch": ["pytorch"],
    "Spark": ["spark", "pyspark"],
    "GA4": ["ga4", "google analytics 4"],
}

LOCATION_CENTRES = {
    "altona": (53.5505, 9.9350, "Altona"),
    "eimsbüttel": (53.5748, 9.9510, "Eimsbüttel"),
    "eimsbuettel": (53.5748, 9.9510, "Eimsbüttel"),
    "hamburg-nord": (53.5964, 10.0071, "Hamburg-Nord"),
    "wandsbek": (53.5753, 10.0757, "Wandsbek"),
    "bergedorf": (53.4871, 10.2108, "Bergedorf"),
    "harburg": (53.4608, 9.9826, "Harburg"),
    "norderstedt": (53.7064, 10.0103, "Norderstedt"),
    "ahrensburg": (53.6751, 10.2393, "Ahrensburg"),
    "pinneberg": (53.6591, 9.8009, "Pinneberg"),
    "reinbek": (53.5084, 10.2520, "Reinbek"),
    "wedel": (53.5830, 9.6980, "Wedel"),
    "seevetal": (53.3868, 10.0352, "Seevetal"),
    "buxtehude": (53.4676, 9.6960, "Buxtehude"),
    "lüneburg": (53.2464, 10.4115, "Lüneburg"),
    "hamburg": (53.5511, 9.9937, "Hamburg"),
}

AGGREGATOR_HOST_TERMS = (
    "stepstone.",
    "indeed.",
    "linkedin.",
    "glassdoor.",
    "stellenanzeigen.",
    "gute-jobs.",
    "careerjet.",
    "oproma.",
    "wearedevelopers.",
    "jobrapido.",
    "talent.com",
    "xing.com",
    "experimentationjobs.com",
    "genaujobs.de",
    "stellenwerk.de",
)


CLOSED_PAGE = re.compile(
    r"\b(?:this (?:job|position|vacancy|posting) (?:is no longer available|has expired|"
    r"has been filled|is closed|is no longer open)|(?:job|vacancy) not found|"
    r"the job you are trying to apply for has been filled|"
    r"(?:diese|das) (?:stelle|stellenausschreibung|stellenangebot) ist "
    r"(?:leider )?(?:nicht mehr (?:verfügbar|online|ausgeschrieben)|abgelaufen|besetzt)|"
    r"stelle (?:wurde nicht gefunden|nicht gefunden)|no longer accepting applications)\b",
    re.IGNORECASE,
)
POSTING_CONTENT = re.compile(
    r"\b(?:job description|apply (?:now|for this (?:job|position))|"
    r"your (?:tasks|role|responsibilities|mission|profile|impact)|what you.ll do|"
    r"jetzt bewerben|auf diese stelle bewerben|online bewerben|get the job|"
    r"(?:dein|deine|ihre|ihren) (?:aufgaben|profil|mission)|stellenbeschreibung)\b",
    re.IGNORECASE,
)


class ClosedPosting(Exception):
    """The job-specific application page is gone or no longer accepts applications."""


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def clean_text(value: str) -> str:
    value = html.unescape(re.sub(r"<[^>]+>", " ", value or ""))
    return re.sub(r"\s+", " ", value).strip()


def parse_date(value: Any) -> date | None:
    """Parse useful posting dates while rejecting placeholder epoch values."""
    text = clean_text(str(value or ""))[:10]
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    return parsed if 2000 <= parsed.year <= datetime.now(timezone.utc).year + 2 else None


def extract_application_deadline(job: dict[str, Any]) -> str:
    for field in ("application_deadline", "valid_through", "validThrough"):
        parsed = parse_date(job.get(field))
        if parsed:
            return parsed.isoformat()

    text = clean_text(str(job.get("description", "")))
    label = r"(?i)(?:application\s+deadline|apply\s+by|bewerbungsfrist|bewerbungsschluss|bis\s+spätestens)\D{0,32}"
    iso = re.search(label + r"(20\d{2}-\d{2}-\d{2})", text)
    if iso and (parsed := parse_date(iso.group(1))):
        return parsed.isoformat()
    numeric = re.search(label + r"(\d{1,2})[./-](\d{1,2})[./-](20\d{2})", text)
    if numeric:
        try:
            return date(int(numeric.group(3)), int(numeric.group(2)), int(numeric.group(1))).isoformat()
        except ValueError:
            return ""

    named = re.search(label + r"(\d{1,2})\s+([a-zä]+)\s+(20\d{2})", text)
    if not named:
        return ""
    months = {
        "january": 1, "januar": 1, "february": 2, "februar": 2,
        "march": 3, "märz": 3, "maerz": 3, "april": 4, "may": 5,
        "mai": 5, "june": 6, "juni": 6, "july": 7, "juli": 7,
        "august": 8, "september": 9, "october": 10, "oktober": 10,
        "november": 11, "december": 12, "dezember": 12,
    }
    month = months.get(named.group(2).lower())
    if not month:
        return ""
    try:
        return date(int(named.group(3)), month, int(named.group(1))).isoformat()
    except ValueError:
        return ""


def is_direct_application_url(job: dict[str, Any]) -> bool:
    """Reject aggregators and generic result pages; keep job-specific BA pages."""
    try:
        parsed = urllib.parse.urlparse(str(job.get("url", "")))
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host or parsed.username:
        return False
    if any(term in host for term in AGGREGATOR_HOST_TERMS):
        return False
    path = urllib.parse.unquote(parsed.path).rstrip("/").lower() or "/"
    if host == "arbeitsagentur.de" or host.endswith(".arbeitsagentur.de"):
        return bool(re.fullmatch(r"/jobsuche/jobdetail/[^/]+", path))
    query = urllib.parse.parse_qs(parsed.query)
    if host == "verbund.edeka":
        return path.startswith("/karriere/stellenbörse/stelle-") and bool(query.get("id"))
    if host in {"www.google.com", "google.com"}:
        return bool(re.match(r"^/about/careers/applications/jobs/results/\d", path))
    has_job_id = any(key.lower() in {"jobid", "job_id", "gh_jid", "vacancyid"} for key in query)
    if has_job_id or (query.get("action") == ["view"] and query.get("id")):
        return True
    if host == "jobs.smartrecruiters.com":
        return bool(re.fullmatch(r"/[^/]+/\d+[^/]*", path))
    if host in {"jobs.lever.co", "jobs.eu.lever.co"}:
        return bool(re.fullmatch(r"/[^/]+/[0-9a-f-]{36}(?:/apply)?", path))
    if host == "join.com":
        return bool(re.fullmatch(r"/companies/[^/]+/\d+[^/]*", path))
    segments = path.split("/")
    generic = {"search", "search-results", "results", "open-positions", "job-search",
               "home", "all", "index", "view-all", "list"}
    return not any(part in generic for part in segments) and bool(re.search(
        r"/(?:jobs?|vacanc(?:y|ies)|positions?|requisitions?|jobdetail|job-details?|"
        r"stellenausschreibung|stellenangebot)/[^/]+"
        r"|/job-offers/detail/[^/]+|[/-]jid-\d+|[-/]j\d+\.html$|/job-[^/]+_\d+$",
        path,
    ))


def repair_application_url(job: dict[str, Any]) -> dict[str, Any]:
    """Replace an intermediary BA result URL with its stable BA detail page."""
    repaired = dict(job)
    reference = str(repaired.get("ba_reference", "")).strip()
    if reference and not is_direct_application_url(repaired):
        repaired["url"] = (
            "https://www.arbeitsagentur.de/jobsuche/jobdetail/"
            f"{urllib.parse.quote(reference, safe='-')}"
        )
    return repaired


def map_position(
    job: dict[str, Any], company_locations: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    location = str(job.get("location", "")).lower()
    match = next(
        (value for key, value in LOCATION_CENTRES.items() if key in location),
        None,
    )
    if not match:
        return None
    if company_locations is None:
        company_locations = (
            read_json(COMPANY_LOCATIONS_PATH).get("locations", {})
            if COMPANY_LOCATIONS_PATH.exists()
            else {}
        )
    elif "locations" in company_locations:
        company_locations = company_locations.get("locations", {})
    office = company_locations.get(str(job.get("company", "")), {})
    if office.get("latitude") is not None and office.get("longitude") is not None:
        return {
            "latitude": round(float(office["latitude"]), 6),
            "longitude": round(float(office["longitude"]), 6),
            "label": str(
                office.get("map_label") or f"{job.get('company')} · Hamburg office"
            ),
            "precision": "verified employer office",
            "address": str(office.get("address", "")),
            "source_url": str(office.get("source_url", "")),
            "osm_url": str(office.get("osm_url", "")),
            "location_note": str(
                office.get("location_note")
                or "Employer office reference; the vacancy may use another worksite."
            ),
        }
    latitude, longitude, label = match
    digest = hashlib.sha1(
        f"{job.get('company')}|{job.get('title')}".encode("utf-8")
    ).digest()
    # City-level postings share a coordinate, so add a stable, small visual offset.
    latitude += ((digest[0] / 255) - 0.5) * 0.018
    longitude += ((digest[1] / 255) - 0.5) * 0.030
    return {
        "latitude": round(latitude, 5),
        "longitude": round(longitude, 5),
        "label": label,
        "precision": "city area",
    }


def archive_reason(
    job: dict[str, Any], target_date: date, retention_days: int
) -> str:
    deadline = parse_date(job.get("application_deadline"))
    if deadline and deadline < target_date:
        return f"Application deadline passed on {deadline.isoformat()}"
    if job.get("link_archive_reason"):
        return str(job["link_archive_reason"])
    last_seen = parse_date(job.get("last_verified") or job.get("last_seen"))
    if not deadline and last_seen and last_seen <= target_date - timedelta(days=retention_days):
        return f"Last confirmed on {last_seen.isoformat()}"
    return ""


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.link_labels: dict[str, str] = {}
        self._anchor = ""
        self._anchor_parts: list[str] = []
        self.json_ld: list[str] = []
        self.text_parts: list[str] = []
        self.h1_parts: list[str] = []
        self.title_parts: list[str] = []
        self._json_depth = 0
        self._ignored_depth = 0
        self._h1_depth = 0
        self._title_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "a" and values.get("href"):
            self._anchor = values["href"] or ""
            self._anchor_parts = []
            self.links.append(self._anchor)
        onclick = values.get("onclick") or ""
        match = re.search(
            r"(?:window\.)?location(?:\.href)?\s*=\s*['\"]([^'\"]+)", onclick
        )
        if match:
            self.links.append(match.group(1))
        if tag == "script":
            if "ld+json" in (values.get("type") or ""):
                self._json_depth += 1
            else:
                self._ignored_depth += 1
        elif tag in {"style", "noscript", "svg"}:
            self._ignored_depth += 1
        if tag == "h1":
            self._h1_depth += 1
        if tag == "title":
            self._title_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._anchor:
            label = clean_text(" ".join(self._anchor_parts))
            if label:
                self.link_labels[self._anchor] = label
            self._anchor = ""
        if tag == "script":
            if self._json_depth:
                self._json_depth -= 1
            elif self._ignored_depth:
                self._ignored_depth -= 1
        elif tag in {"style", "noscript", "svg"} and self._ignored_depth:
            self._ignored_depth -= 1
        if tag == "h1" and self._h1_depth:
            self._h1_depth -= 1
        if tag == "title" and self._title_depth:
            self._title_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._json_depth:
            self.json_ld.append(data)
            return
        if self._ignored_depth:
            return
        if data.strip():
            if self._anchor:
                self._anchor_parts.append(data)
            self.text_parts.append(data.strip())
            if self._h1_depth:
                self.h1_parts.append(data.strip())
            if self._title_depth:
                self.title_parts.append(data.strip())

    @property
    def page_text(self) -> str:
        return clean_text(" ".join(self.text_parts))


class CareerRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, check_url):
        self.check_url = check_url

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass
class Fetcher:
    user_agent: str
    delay: float

    def __post_init__(self) -> None:
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._last_request = 0.0
        self._opener = urllib.request.build_opener(CareerRedirect(self._check_url))
        self._get_cached = lru_cache(maxsize=80)(self._fetch)

    def get(self, url: str) -> tuple[str, str]:
        return self._get_cached(url)

    def _robot_parser(self, url: str) -> urllib.robotparser.RobotFileParser:
        parsed = urllib.parse.urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots:
            parser = urllib.robotparser.RobotFileParser(
                urllib.parse.urljoin(origin, "/robots.txt")
            )
            request = urllib.request.Request(parser.url, headers={"User-Agent": self.user_agent})
            try:
                with urllib.request.urlopen(request, timeout=8) as response:
                    parser.parse(response.read(256_000).decode("utf-8", errors="replace").splitlines())
            except urllib.error.HTTPError as exc:
                parser.allow_all = exc.code in {404, 410}
                parser.disallow_all = not parser.allow_all
            except OSError:
                parser.disallow_all = True
            self._robots[origin] = parser
        return self._robots[origin]

    def _check_url(self, url: str) -> None:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username:
            raise PermissionError(f"Unsupported career URL: {url}")
        if not self._robot_parser(url).can_fetch(self.user_agent, url):
            raise PermissionError(f"robots.txt does not allow collection: {url}")

    def _fetch(self, url: str) -> tuple[str, str]:
        self._check_url(url)
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/json",
            },
        )
        try:
            with self._opener.open(request, timeout=8) as response:
                payload = response.read(2_500_000)
                charset = response.headers.get_content_charset() or "utf-8"
                final_url = response.geturl()
        finally:
            self._last_request = time.monotonic()
        return final_url, payload.decode(charset, errors="replace")


def find_job_posting(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        kind = value.get("@type")
        if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
            return value
        for child in value.values():
            found = find_job_posting(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = find_job_posting(child)
            if found:
                return found
    return None


def location_from_json_ld(value: Any) -> str:
    if isinstance(value, list):
        locations = [location_from_json_ld(item) for item in value]
        return " / ".join(item for item in locations if item)
    if not isinstance(value, dict):
        return ""
    address = value.get("address", value)
    if not isinstance(address, dict):
        return clean_text(str(address))
    parts = [
        address.get("addressLocality"),
        address.get("addressRegion"),
        address.get("addressCountry"),
    ]
    return ", ".join(
        str(part)
        for part in parts
        if part and str(part).strip().lower() not in {"unavailable", "none", "null"}
    )


def salary_from_json_ld(value: dict[str, Any]) -> tuple[int | None, int | None]:
    salary = value.get("baseSalary")
    if not isinstance(salary, dict):
        return None, None
    amount = salary.get("value", salary)
    if isinstance(amount, dict):
        lower = amount.get("minValue")
        upper = amount.get("maxValue")
        unit = str(amount.get("unitText", salary.get("unitText", "YEAR"))).upper()
    else:
        lower = upper = amount
        unit = str(salary.get("unitText", "YEAR")).upper()
    try:
        factor = 12 if "MONTH" in unit else 1
        return int(float(lower) * factor), int(float(upper) * factor)
    except (TypeError, ValueError):
        return None, None


def parse_advertised_salary(text: str) -> tuple[int | None, int | None]:
    patterns = [
        r"(?i)(\d{2,3})\s*k\s*(?:€|eur)?\s*[-–—]\s*(\d{2,3})\s*k",
        r"(?i)(\d{2,3})[.,]000\s*(?:€|eur)?\s*[-–—]\s*(\d{2,3})[.,]000",
        r"(?i)salary\s+range\D{0,20}(\d{2,3})\s*k\s*[-–—]\s*(\d{2,3})\s*k",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return int(match.group(1)) * 1000, int(match.group(2)) * 1000
    return None, None


def infer_title(parser: PageParser, url: str) -> str:
    if parser.h1_parts:
        title = clean_text(" ".join(parser.h1_parts))
        title = re.sub(r"(?i)^care changes everything[.!]?\s*", "", title)
        repeated = re.fullmatch(r"(.+?)\s+\1", title)
        return repeated.group(1) if repeated else title
    if parser.title_parts:
        return clean_text(" ".join(parser.title_parts).split("|")[0])
    slug = urllib.parse.urlparse(url).path.rstrip("/").split("/")[-1]
    return slug.replace("-", " ").title()


def focused_page_description(page_text: str, title: str) -> str:
    """Start near the role heading instead of navigation repeated before it."""
    positions = [
        match.start()
        for match in re.finditer(re.escape(title), page_text, flags=re.IGNORECASE)
    ]
    start = positions[1] if len(positions) > 1 else positions[0] if positions else 0
    focused = page_text[start : start + 6000]
    repeated_prefix = f"{title} {title}".lower()
    while focused.lower().startswith(repeated_prefix):
        focused = focused[len(title) :].lstrip()
    return focused


def structured_posting(parser: PageParser) -> dict[str, Any] | None:
    for raw in parser.json_ld:
        try:
            posting = find_job_posting(json.loads(raw))
        except json.JSONDecodeError:
            continue
        if posting and posting.get("title") and posting.get("description"):
            return posting
    return None


def normalize_job(
    url: str, parser: PageParser, company: str, discovery_source: str,
    posting: dict[str, Any] | None,
) -> dict[str, Any]:
    if posting:
        salary_min, salary_max = salary_from_json_ld(posting)
        job = {
            "title": clean_text(str(posting.get("title", ""))),
            "company": company,
            "location": location_from_json_ld(posting.get("jobLocation")),
            "work_mode": "Remote" if str(posting.get("jobLocationType", "")).upper() == "TELECOMMUTE" else "",
            "level": "",
            "url": url,
            "date_posted": clean_text(str(posting.get("datePosted", ""))),
            "valid_through": clean_text(str(posting.get("validThrough", ""))),
            "description": clean_text(str(posting.get("description", ""))),
            "discovery_source": discovery_source,
        }
        if salary_min and salary_max:
            job.update(
                {
                    "salary_min": salary_min,
                    "salary_max": salary_max,
                    "salary_currency": "EUR",
                    "salary_source": "Employer advertised",
                }
            )
    else:
        title = infer_title(parser, url)
        job = {
            "title": title,
            "company": company,
            "location": "Hamburg, Germany"
            if "hamburg" in parser.page_text.lower()
            else "",
            "work_mode": "Hybrid" if "hybrid" in parser.page_text.lower() else "",
            "level": "",
            "url": url,
            "date_posted": "",
            "valid_through": "",
            "description": focused_page_description(parser.page_text, title),
            "discovery_source": discovery_source,
        }

    if not job.get("work_mode"):
        page_text = str(job.get("description", "")).lower()
        location = str(job.get("location", "")).lower()
        if "remote" in location or any(term in page_text for term in ["fully remote", "100% remote"]):
            job["work_mode"] = "Remote"
        elif any(
            term in page_text
            for term in [
                "hybrid",
                "hybrides arbeiten",
                "mobiles arbeiten",
                "mobile working",
                "homeoffice",
                "home-office",
            ]
        ):
            job["work_mode"] = "Hybrid / mobile work"
        elif any(term in page_text for term in ["on-site", "onsite"]):
            job["work_mode"] = "On-site"

    if not job.get("salary_min"):
        lower, upper = parse_advertised_salary(str(job.get("description", "")))
        if lower and upper:
            job.update(
                {
                    "salary_min": lower,
                    "salary_max": upper,
                    "salary_currency": "EUR",
                    "salary_source": "Employer advertised",
                }
            )
    job["application_deadline"] = extract_application_deadline(job)
    return job


def application_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"gclid", "fbclid"}
    ]
    return parsed._replace(query=urllib.parse.urlencode(query), fragment="").geturl()


def read_employer_job(
    url: str, company: str, source: str, fetcher: Fetcher,
    allowed_hosts: tuple[str, ...] = (),
) -> dict[str, Any]:
    if not is_direct_application_url({"url": url}):
        raise ClosedPosting("The link is not a job-specific employer page")
    host = urllib.parse.urlsplit(url).hostname
    try:
        final_url, page = fetcher.get(url)
    except urllib.error.HTTPError as exc:
        if exc.code in {404, 410}:
            raise ClosedPosting(f"Employer posting returned HTTP {exc.code}") from exc
        raise
    final_host = urllib.parse.urlsplit(final_url).hostname
    if not is_direct_application_url({"url": final_url}):
        raise ClosedPosting("Application link redirects away from the vacancy")
    if final_host != host and not company_owns_url(final_url, {"domains": allowed_hosts}):
        raise PermissionError("Employer link redirected to an unverified domain")
    parser = PageParser()
    parser.feed(page)
    posting = structured_posting(parser)
    if CLOSED_PAGE.search(parser.page_text):
        raise ClosedPosting("Employer page says the vacancy has closed")
    if not posting:
        heading = clean_text(" ".join(parser.h1_parts or parser.title_parts))
        if re.fullmatch(
            r"(?:jobs?|stellenangebote|karriere|career[s]?|page not found|404|"
            r"job search|job results|search jobs|open positions|aktuelle stellenangebote)"
            r"[\s|–—-]*", heading, re.IGNORECASE,
        ):
            raise ClosedPosting("The page no longer shows a specific vacancy")
        if not heading or not POSTING_CONTENT.search(parser.page_text):
            raise OSError("Page did not provide verifiable vacancy content")
    return normalize_job(application_url(final_url), parser, company, source, posting)


def title_matches(expected: str, actual: str) -> bool:
    def words(title: str) -> set[str]:
        return set(re.findall(r"\b[^\W\d_]{3,}\b", title.casefold()))
    left, right = words(expected), words(actual)
    return bool(left and right) and (
        left == right or len(left & right) >= max(2, 0.65 * min(len(left), len(right)))
    )


def experimentation_application_url(url: str, fetcher: Fetcher) -> str:
    _, page = fetcher.get(url)
    # The board marks the employer's application link in the WP Job Manager block.
    application = re.search(r'<div\b[^>]*class=["\x27][^"\x27]*\bapplication_details\b[^"\x27]*["\x27][^>]*>(.*?)</div>',
                            page, flags=re.IGNORECASE | re.DOTALL)
    if application:
        parser = PageParser()
        parser.feed(application.group(1))
        for link in parser.links:
            target = urllib.parse.urljoin(url, link)
            if is_direct_application_url({"url": target}):
                return application_url(target)
    raise ClosedPosting("The discovery source has no direct employer application link")


def verify_application(
    candidate: dict[str, Any], fetcher: Fetcher, today: date,
    discovery: dict[str, Any],
) -> dict[str, Any]:
    job = repair_application_url(candidate)
    if not job.get("id") and parse_date(job.get("last_verified")) == today:
        return job
    source = str(job.get("discovery_source", ""))
    url = str(job.get("url", ""))
    ba_date = parse_date(job.get("ba_query_date"))
    ba_reference = str(job.get("ba_reference", ""))
    company = str(job.get("company", ""))
    canonical = canonical_company_name(company)
    watched = next((item for item in discovery["company_watchlist"] if item["name"] == canonical), {})
    allowed_hosts = tuple(watched.get("domains", []))
    try:
        if source == "Experimentation Jobs" and not is_direct_application_url(job):
            if urllib.parse.urlsplit(url).hostname != "experimentationjobs.com":
                raise ClosedPosting("The discovery source has no direct employer application link")
            url = experimentation_application_url(url, fetcher)
        if ba_reference and urllib.parse.urlsplit(url).hostname == "www.arbeitsagentur.de":
            raise OSError("BA vacancy is checked through its Jobsuche endpoint")
        verified = read_employer_job(url, company, source, fetcher, allowed_hosts)
        if not title_matches(str(job.get("title", "")), verified["title"]):
            raise ClosedPosting("The application page now shows a different vacancy")
    except (ClosedPosting, OSError, ValueError) as exc:
        if ba_reference and ba_date and (ba_date == today or not isinstance(exc, ClosedPosting)):
            ba_url = "https://www.arbeitsagentur.de/jobsuche/jobdetail/" + urllib.parse.quote(ba_reference, safe="-")
            return {**job, "url": ba_url, "last_verified": ba_date.isoformat(),
                    "last_seen": ba_date.isoformat(), "freshness": f"BA listing checked {ba_date.isoformat()}"}
        if isinstance(exc, ClosedPosting):
            job["link_archive_reason"] = str(exc)
        elif not parse_date(job.get("last_verified")):
            job["link_archive_reason"] = "Employer posting could not be verified"
        elif not is_direct_application_url(job):
            job["link_archive_reason"] = "No direct employer application link"
        return job
    merged = {**job, **{key: value for key, value in verified.items() if value}}
    for field in ("matched_skills", "skill_gaps", "domain_fit"):
        merged.pop(field, None)
    merged["last_verified"] = merged["last_seen"] = today.isoformat()
    merged["freshness"] = f"Employer page checked {today.isoformat()}"
    return merged


def discover_jobs(
    source: dict[str, Any], fetcher: Fetcher, max_details: int
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    priority_links = [str(url) for url in source.get("detail_urls", [])]
    links: set[str] = set(priority_links)
    for discovery_url in source["discovery_urls"]:
        try:
            listing_url, page = fetcher.get(discovery_url)
        except (OSError, ValueError) as exc:
            errors.append(f"{source['company']}: {type(exc).__name__}: {exc}")
            continue
        parser = PageParser()
        parser.feed(page)
        for href in parser.links:
            url = urllib.parse.urljoin(listing_url, href).split("#")[0]
            parsed = urllib.parse.urlparse(url)
            if parsed.hostname not in source["allowed_hosts"]:
                continue
            if source["link_pattern"].lower() not in url.lower():
                continue
            link_text = urllib.parse.unquote(f"{url} {parser.link_labels.get(href, '')}").lower()
            filter_by_url = source.get("filter_links_by_url", True)
            if not filter_by_url or any(
                term in link_text for term in source["include_terms"]
            ):
                links.add(url)

    jobs: list[dict[str, Any]] = []
    ordered_links = priority_links + sorted(links - set(priority_links))
    for url in ordered_links[:min(max_details, int(source.get("max_details", max_details)))]:
        try:
            job = read_employer_job(
                url, source["company"], "Official career page", fetcher,
                tuple(source["allowed_hosts"]),
            )
        except ClosedPosting:
            continue
        except (OSError, ValueError) as exc:
            errors.append(f"{url}: {type(exc).__name__}: {exc}")
            continue
        detail_haystack = " ".join(
            [
                str(job.get("title", "")),
                str(job.get("description", "")),
            ]
        ).lower()
        relevance_haystack = (
            str(job.get("title", "")).lower()
            if source.get("filter_details_by_title")
            else detail_haystack
        )
        if not any(term in relevance_haystack for term in source["include_terms"]):
            continue
        location_haystack = (f"{detail_haystack} {job.get('location', '')}").lower()
        if source.get("location_terms") and not any(
            term in location_haystack for term in source["location_terms"]
        ):
            continue
        job["last_verified"] = job["last_seen"] = datetime.now(timezone.utc).date().isoformat()
        job["freshness"] = f"Employer page checked {job['last_verified']}"
        jobs.append(job)
    return jobs, errors


def relevant_role_title(title: str, discovery: dict[str, Any]) -> bool:
    if contains_term(title, ["data protection", "datenschutz", "privacy counsel"]):
        return False
    if contains_term(title, discovery["role_terms"]):
        return True
    title = title.lower()
    return bool(
        re.search(r"\b(?:analyst\w*|analytik\w*|datenanalys\w*|economists?|ökonom\w*|volkswirt\w*)\b", title)
        or (
            contains_term(title, ["analytics", "data science", "business intelligence", "bi", "datenanalyse"])
            and re.search(r"\b(?:manag\w*|lead\w*|head|director|leitung|consultant\w*|berater\w*|specialist\w*)\b", title)
        )
    )


def job_matches_preferences(job: dict[str, Any], discovery: dict[str, Any]) -> bool:
    text = " ".join(
        str(job.get(field, ""))
        for field in ["title", "company", "description", "location", "url"]
    )
    if contains_term(text, discovery["blocked_terms"]):
        return False
    title = str(job.get("title", ""))
    blocked_title_terms = discovery.get("blocked_title_terms", [])
    if any(
        re.search(rf"\b{re.escape(str(term))}\b", title, flags=re.IGNORECASE)
        for term in blocked_title_terms
    ):
        return False
    if re.search(r"\bscientists?\b", title, flags=re.IGNORECASE) and not contains_term(
        title, discovery.get("scientist_title_qualifiers", [])
    ):
        return False
    if contains_term(str(job.get("company", "")), discovery["blocked_companies"]):
        return False
    if "search page" in str(job.get("discovery_source", "")).lower():
        return False
    if str(job.get("discovery_source", "")).strip() and (
        not is_direct_application_url(job) or not relevant_role_title(title, discovery)
    ):
        return False
    if str(job.get("discovery_source", "")).startswith(
        "Brave Search"
    ) and discovery.get("require_watchlist_company", False):
        watched_companies = {
            str(company["name"]) for company in discovery["company_watchlist"]
        }
        if str(job.get("company", "")) not in watched_companies:
            return False
        if not is_company_application_url(
            str(job.get("url", "")), str(job.get("company", "")), discovery
        ) and not job.get("last_verified"):
            return False

    return True


def assess_work_mode_fit(
    job: dict[str, Any], discovery: dict[str, Any]
) -> dict[str, str]:
    """Label work-mode evidence without hiding otherwise relevant roles."""
    title = str(job.get("title", "")).lower()
    work_mode = str(job.get("work_mode", "")).strip().lower()
    location = str(job.get("location", "")).lower()
    description = str(job.get("description", "")).lower()
    text = f"{title} {work_mode} {location} {description}"
    in_hamburg_area = contains_term(text, discovery["hamburg_area_terms"])

    if any(term in f"{title} {work_mode}" for term in ["on-site", "onsite", "on site"]):
        return {
            "work_mode_fit": "mismatch",
            "work_mode_note": "Appears to require regular on-site work",
        }

    if work_mode.startswith("hybrid"):
        if in_hamburg_area:
            return {
                "work_mode_fit": "fit",
                "work_mode_note": "Hybrid work in the Hamburg area is stated",
            }
        return {
            "work_mode_fit": "mismatch",
            "work_mode_note": "Hybrid role, but not clearly based near Hamburg",
        }

    if work_mode.startswith("remote"):
        ineligible_regions = [
            "usa",
            "united states",
            "canada",
            "united kingdom",
            "uk only",
            "india",
            "australia",
            "brazil",
        ]
        if contains_term(text, ineligible_regions) and not contains_term(
            text,
            ["germany", "deutschland", "europe", "eu", "emea", "global", "worldwide"],
        ):
            return {
                "work_mode_fit": "mismatch",
                "work_mode_note": "Remote region does not appear to include Germany",
            }
        if in_hamburg_area or contains_term(
            text,
            ["germany", "deutschland", "europe", "eu", "emea", "global", "worldwide"],
        ):
            return {
                "work_mode_fit": "fit",
                "work_mode_note": "Remote eligibility appears compatible with Hamburg",
            }
        return {
            "work_mode_fit": "unclear",
            "work_mode_note": "Remote role, but regional eligibility needs checking",
        }

    return {
        "work_mode_fit": "unclear",
        "work_mode_note": "Hybrid or remote policy is not stated; verify on the job page",
    }


def infer_level(job: dict[str, Any]) -> str:
    title = str(job.get("title", "")).lower()
    checks = {
        "student": r"working student|werkstudent\w*",
        "intern": r"intern|internship|praktika|praktikum|praktikant\w*",
        "junior": r"junior|entry[- ]level|graduate|trainee|associate (?:consultant|analyst)|berufseinsteig\w*",
        "staff": r"staff|principal",
        "lead": r"lead|head of|director|teamlead|teamleitung|bereichsleitung",
        "manager": r"manager|managerin",
        "senior": r"senior|expert|expertin",
        "mid": r"mid[- ]level",
    }
    for level, pattern in checks.items():
        if re.search(rf"\b(?:{pattern})\b", title):
            return level
    current = str(job.get("level", "")).lower()
    return current if current in LEVEL_FACTORS else "experienced"


def role_family(title: str) -> str:
    title = title.lower()
    if re.search(r"\b(?:economists?|econometr\w*|ökonom\w*|volkswirt\w*|policy analys\w*)\b", title):
        return "economics"
    if re.search(r"\b(?:consultant\w*|berater\w*|consulting)\b", title):
        return "consulting"
    if "analytics engineer" in title:
        return "analytics_engineering"
    if "data engineer" in title:
        return "data_engineering"
    if "product" in title and ("analyst" in title or "data" in title):
        return "product_analytics"
    if "data scientist" in title or "scientist" in title:
        return "data_science"
    if "data analyst" in title or "insight" in title:
        return "data_analytics"
    if (
        "business analyst" in title
        or "business intelligence" in title
        or re.search(r"\bbi\b", title)
    ):
        return "business_analytics"
    if re.search(r"\b(?:analyst\w*|analytics|datenanalys\w*)\b", title):
        return "data_analytics"
    return "other"


def title_fit(title: str, profile: dict[str, Any]) -> tuple[float, str]:
    title_low = title.lower()
    best_score = 0.0
    best_title = ""
    title_tokens = set(re.findall(r"[a-z]+", title_low))
    for target in profile["target_roles"]:
        target_low = target["title"].lower()
        target_tokens = set(re.findall(r"[a-z]+", target_low))
        overlap = len(title_tokens & target_tokens) / max(len(target_tokens), 1)
        if target_low in title_low:
            overlap = 1.0
        score = overlap * float(target["weight"])
        if score > best_score:
            best_score = score
            best_title = target["title"]
    return min(best_score, 1.0), best_title


def matched_skills(
    job: dict[str, Any], profile: dict[str, Any]
) -> tuple[list[str], float]:
    text = f"{job.get('title', '')} {job.get('description', '')}".lower()
    previous_matches = set(job.get("matched_skills", []))
    matches: list[tuple[str, int]] = []
    for skill in profile["skills"]:
        if skill["name"] in previous_matches or any(keyword in text for keyword in skill["keywords"]):
            matches.append((skill["name"], int(skill["weight"])))
    matches.sort(key=lambda item: (-item[1], item[0]))
    weight = sum(item[1] for item in matches)
    return [item[0] for item in matches], min(weight / 30, 1.0)


def job_gaps(job: dict[str, Any], profile: dict[str, Any]) -> list[str]:
    text = f"{job.get('title', '')} {job.get('description', '')}".lower()
    profile_text = json.dumps(profile).lower()
    previous_gaps = set(job.get("skill_gaps", []))
    gaps = []
    for label, keywords in GAP_KEYWORDS.items():
        if (label in previous_gaps or any(keyword in text for keyword in keywords)) and not any(
            keyword in profile_text for keyword in keywords
        ):
            gaps.append(label)
    return gaps[:4]


def score_job(job: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    title_score, target_title = title_fit(str(job["title"]), profile)
    skills, skill_score = matched_skills(job, profile)
    level = infer_level(job)
    level_score = {
        "staff": 0.75,
        "lead": 0.8,
        "manager": 0.78,
        "senior": 1.0,
        "experienced": 0.92,
        "mid": 0.9,
        "junior": 0.35,
        "student": 0.05,
        "intern": 0.05,
    }.get(level, 0.7)
    text = f"{job.get('location', '')} {job.get('work_mode', '')}".lower()
    work_mode_fit = str(job.get("work_mode_fit", "unclear"))
    location_score = {"fit": 1.0, "unclear": 0.65, "mismatch": 0.2}.get(
        work_mode_fit, 0.65
    )
    domain_text = f"{job.get('description', '')} {job.get('company', '')}".lower()
    domain_fit = str(job.get("domain_fit", ""))
    if any(term in domain_text for term in ["e-commerce", "ecommerce", "retail"]):
        domain_fit = "retail"
    elif not domain_fit and "product" in domain_text:
        domain_fit = "product"
    domain_score = 1.0 if domain_fit else 0.55
    score = round(
        30 * title_score
        + 40 * skill_score
        + 15 * level_score
        + 10 * location_score
        + 5 * domain_score
    )
    reasons = []
    if target_title:
        reasons.append(f"Role alignment: {target_title}")
    if skills:
        reasons.append("Skill overlap: " + ", ".join(skills[:4]))
    if "hamburg" in text:
        reasons.append("Hamburg location")
    if domain_fit == "retail":
        reasons.append("Relevant e-commerce / retail domain")
    job["level"] = level
    job["match_score"] = min(score, 99)
    job["matched_skills"] = skills
    job["domain_fit"] = domain_fit
    job["fit_reasons"] = reasons[:4]
    job["skill_gaps"] = job_gaps(job, profile)
    return job


def estimate_salary(job: dict[str, Any]) -> dict[str, Any]:
    salary_source = str(job.get("salary_source", "")).lower()
    has_published_range = (
        job.get("salary_min")
        and job.get("salary_max")
        and not salary_source.startswith("estimate:")
    )
    if has_published_range:
        job["salary_mid"] = round((int(job["salary_min"]) + int(job["salary_max"])) / 2)
        job["salary_confidence"] = "high"
        job.setdefault("salary_source", "Employer advertised")
        return job

    family = role_family(str(job["title"]))
    level = infer_level(job)
    midpoint = round(SALARY_BENCHMARKS[family] * LEVEL_FACTORS[level] / 1000) * 1000
    direct_benchmark = family in {"data_science", "data_analytics"}
    spread = 0.18 if direct_benchmark else 0.25
    job.update(
        {
            "salary_min": round(midpoint * (1 - spread) / 1000) * 1000,
            "salary_mid": midpoint,
            "salary_max": round(midpoint * (1 + spread) / 1000) * 1000,
            "salary_currency": "EUR",
            "salary_source": (
                f"Estimate: BA Entgeltatlas {ENTGELTATLAS_YEAR} role benchmark, adjusted for seniority"
                if direct_benchmark else "Estimate: indicative role-family and seniority model"
            ),
            "salary_confidence": "medium" if direct_benchmark else "low",
        }
    )
    return job


def median_eur(values: list[int]) -> int:
    ordered = sorted(values)
    if not ordered:
        return 0
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return round((ordered[middle - 1] + ordered[middle]) / 2)


def salary_reference(active: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a market signal that can raise, but never lower, the official anchor."""
    published = [
        int(job["salary_mid"])
        for job in active
        if str(job.get("salary_source", "")).lower().startswith("employer")
    ]
    comparable = [
        int(job["salary_mid"])
        for job in active
        if str(job.get("salary_source", "")).lower().startswith("employer")
        and (
            role_family(str(job.get("title", ""))) == "data_science"
            or "data scientist" in str(job.get("title", "")).lower()
        )
    ]
    published_median = median_eur(published)
    comparable_median = median_eur(comparable)
    official_benchmark = SALARY_BENCHMARKS["data_science"]
    uplift_applied = (
        len(comparable) >= PUBLISHED_SALARY_MIN_COMPARABLE
        and comparable_median > official_benchmark
    )
    return {
        "salary_benchmark_annual_eur": official_benchmark,
        "published_salary_count": len(published),
        "published_salary_median_eur": published_median,
        "comparable_published_salary_count": len(comparable),
        "comparable_published_salary_median_eur": comparable_median,
        "published_salary_minimum_sample": PUBLISHED_SALARY_MIN_COMPARABLE,
        "published_salary_uplift_applied": uplift_applied,
        "market_salary_reference_eur": (
            comparable_median if uplift_applied else official_benchmark
        ),
        "market_salary_reference_source": (
            "Median of comparable employer-published Data Scientist ranges"
            if uplift_applied
            else f"Entgeltatlas {ENTGELTATLAS_YEAR} annualised median floor"
        ),
    }


def deduplicate(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def quality(job: dict[str, Any]) -> tuple[str, int]:
        source = str(job.get("discovery_source", "")).lower()
        score = len(str(job.get("description", "")))
        if "official career" in source:
            score += 5000
        if contains_term(str(job.get("location", "")), ["hamburg"]):
            score += 8000
        if not job.get("url", "").startswith("https://www.arbeitsagentur.de/jobsuche/jobdetail/"):
            score += 20_000
        if str(job.get("salary_source", "")).lower().startswith("employer"):
            score += 10000
        return str(job.get("last_verified", "")), score

    unique: dict[str, dict[str, Any]] = {}
    for job in jobs:
        title = str(job.get("title", "")).lower()
        title = re.sub(
            r"\((?:(?:[mfwxd]\s*[|/]\s*)+[mfwxd]|all genders)[^)]*\)",
            " ",
            title,
        )
        title = re.sub(
            r"\b(?:onsite|on-site|hybrid|remote)(?:\s+(?:in|or|within))?.*$",
            " ",
            title,
        )
        title = re.sub(r"\W+", " ", title).strip()
        company = re.sub(r"\W+", " ", str(job.get("company", "")).lower()).strip()
        key = f"{company}::{title}"
        if key not in unique:
            unique[key] = dict(job)
            continue
        existing = unique[key]
        winner, other = (
            (dict(job), existing)
            if quality(job) > quality(existing)
            else (existing, job)
        )
        if other.get("id") and winner["url"] == other["url"]:
            winner["id"] = other["id"]
        for field in ["work_mode", "location", "date_posted", "application_deadline"]:
            if (
                not str(winner.get(field, "")).strip()
                and str(other.get(field, "")).strip()
            ):
                winner[field] = other[field]
        unique[key] = winner
    return list(unique.values())


def stable_id(job: dict[str, Any]) -> str:
    value = f"{job.get('company')}|{job.get('title')}|{job.get('url')}"
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]


def canonical_company_name(value: str) -> str:
    lowered = value.lower()
    aliases = [
        ("heinemann", "Gebr. Heinemann"),
        ("freenet", "Freenet Group"),
        ("edeka", "EDEKA"),
        ("fielmann", "Fielmann"),
        ("maxingvest", "Maxingvest"),
        ("tchibo", "Tchibo"),
        ("helm", "HELM AG"),
        ("publicis", "Publicis Groupe"),
        ("about you", "ABOUT YOU"),
        ("freenow", "FREE NOW"),
        ("applike", "applike group"),
        ("adjoe", "applike group"),
        ("hermes", "Hermes Germany"),
        ("körber", "Körber"),
        ("koerber", "Körber"),
    ]
    for alias, canonical in aliases:
        if alias in lowered:
            return canonical
    return value


def build_output(
    jobs: list[dict[str, Any]],
    profile: dict[str, Any],
    mode: str,
    errors: list[str],
    discovery: dict[str, Any] | None = None,
    excluded_count: int = 0,
    search_status: str = "",
    experimentation_status: str = "",
    ba_status: str = "",
    previous_archived: list[dict[str, Any]] | None = None,
    target_date: date | None = None,
    company_locations: dict[str, Any] | None = None,
) -> dict[str, Any]:
    discovery = discovery or read_json(DISCOVERY_PATH)
    company_locations = company_locations or (
        read_json(COMPANY_LOCATIONS_PATH).get("locations", {})
        if COMPANY_LOCATIONS_PATH.exists()
        else {}
    )
    target_date = target_date or datetime.now(timezone.utc).date()
    retention_days = int(discovery.get("retention_days", 21))
    canonicalized = []
    for raw in jobs:
        job = repair_application_url(raw)
        job["company"] = canonical_company_name(str(job.get("company", "")))
        job["application_deadline"] = extract_application_deadline(job)
        canonicalized.append(job)
    normalized = []
    current = []
    expired = []
    for job in canonicalized:
        (expired if archive_reason(job, target_date, retention_days) else current).append(job)
    for raw in [*deduplicate(current), *deduplicate(expired)]:
        job = dict(raw)
        job.setdefault("id", stable_id(job))
        job["description"] = clean_text(str(job.get("description", "")))
        if job.get("date_posted") and not parse_date(job.get("date_posted")):
            job["date_posted"] = ""
        if contains_term(str(job.get("location", "")), ["remote"]):
            job["work_mode"] = "Remote"
        job.update(assess_work_mode_fit(job, discovery))
        job = estimate_salary(score_job(job, profile))
        position = map_position(job, company_locations)
        if position:
            job["map"] = position
        job["description"] = job["description"][:900]
        normalized.append(job)

    active: list[dict[str, Any]] = []
    newly_archived: list[dict[str, Any]] = []
    for job in normalized:
        reason = archive_reason(job, target_date, retention_days)
        if reason:
            job["archive_reason"] = reason
            job["archived_at"] = target_date.isoformat()
            newly_archived.append(job)
        else:
            deadline = parse_date(job.get("application_deadline"))
            last_verified = parse_date(job.get("last_verified"))
            if deadline:
                job["archive_on"] = (deadline + timedelta(days=1)).isoformat()
            elif last_verified:
                job["archive_on"] = (last_verified + timedelta(days=retention_days)).isoformat()
            active.append(job)

    active.sort(key=lambda job: (-int(job["match_score"]), job["company"], job["title"]))
    active_keys = {
        f"{job.get('company', '').lower()}::{job.get('title', '').lower()}"
        for job in active
    }
    active_ids = {job["id"] for job in active}
    archived_by_id: dict[str, dict[str, Any]] = {}
    for raw in [*(previous_archived or []), *newly_archived]:
        archived = dict(raw)
        archived.setdefault("id", stable_id(archived))
        if not is_direct_application_url(archived):
            archived["url"] = ""
        archived.pop("link_archive_reason", None)
        key = f"{archived.get('company', '').lower()}::{archived.get('title', '').lower()}"
        if key not in active_keys and archived["id"] not in active_ids:
            archived_by_id[str(archived["id"])] = archived
    archived_jobs = sorted(
        archived_by_id.values(),
        key=lambda item: str(item.get("archived_at", "")),
        reverse=True,
    )[:250]

    reference = salary_reference(active)
    employer_office_mapped = sum(
        job.get("map", {}).get("precision") == "verified employer office"
        for job in active
    )
    city_area_mapped = sum(
        job.get("map", {}).get("precision") == "city area" for job in active
    )
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return {
        "meta": {
            "generated_at": now,
            "mode": mode,
            "job_count": len(active),
            "archived_job_count": len(archived_jobs),
            "location": profile["location"],
            "retention_days": retention_days,
            "employer_office_mapped_job_count": employer_office_mapped,
            "city_area_mapped_job_count": city_area_mapped,
            "salary_benchmark": f"Bundesagentur für Arbeit Entgeltatlas {ENTGELTATLAS_YEAR}",
            "salary_benchmark_url": ENTGELTATLAS_URL,
            **reference,
            "preference_excluded_count": excluded_count,
            "brave_search_status": search_status,
            "experimentation_jobs_status": experimentation_status,
            "ba_jobs_status": ba_status,
            "errors": errors,
        },
        "jobs": active,
        "archived_jobs": archived_jobs,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--offline", action="store_true", help="Use the dated seed snapshot only"
    )
    parser.add_argument(
        "--reindex",
        action="store_true",
        help="Rebuild the current output lifecycle and derived fields without network requests",
    )
    parser.add_argument(
        "--max-details",
        type=int,
        default=24,
        help="Maximum detail pages fetched per company",
    )
    parser.add_argument(
        "--skip-brave",
        action="store_true",
        help="Skip the Brave daily query while still refreshing official pages",
    )
    parser.add_argument(
        "--initialize-brave",
        action="store_true",
        help="One-time bootstrap of every query rotation; never used by schedule",
    )
    parser.add_argument(
        "--skip-experimentation-jobs",
        action="store_true",
        help="Skip Experimentation Jobs while refreshing other live sources",
    )
    parser.add_argument(
        "--skip-ba",
        action="store_true",
        help="Skip the BA Jobsuche API while refreshing other live sources",
    )
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()

    profile = read_json(PROFILE_PATH)
    sources = read_json(SOURCES_PATH)
    discovery = read_json(DISCOVERY_PATH)
    seed = read_json(SEED_PATH)
    try:
        previous_payload = read_json(args.output) if args.output.exists() else {}
    except (json.JSONDecodeError, OSError):
        previous_payload = {}
    previous_meta = previous_payload.get("meta", {})
    previous_jobs = previous_payload.get("jobs", [])
    today = datetime.now(timezone.utc).date()
    retention_days = int(discovery["retention_days"])
    jobs: list[dict[str, Any]] = []
    errors: list[str] = []
    mode = "offline snapshot"
    search_status = "Brave disabled for offline run"
    experimentation_status = "Experimentation Jobs disabled for offline run"
    ba_status = "BA API disabled for offline run"

    if args.reindex:
        jobs.extend(previous_jobs)
        mode = previous_meta.get("mode", "reindexed snapshot")
        errors = previous_meta.get("errors", [])
        search_status = previous_meta.get("brave_search_status", "")
        experimentation_status = previous_meta.get("experimentation_jobs_status", "")
        ba_status = previous_meta.get("ba_jobs_status", "")
    elif args.offline:
        jobs.extend(
            {**job, "freshness": f"Snapshot {seed['snapshot_date']}",
             "last_seen": seed["snapshot_date"], "link_archive_reason": "Dated snapshot"}
            for job in seed["jobs"]
        )
    else:
        fetcher = Fetcher(
            sources["user_agent"], float(sources["request_delay_seconds"])
        )
        for source in sources["sources"]:
            if not source.get("enabled", True):
                continue
            found, source_errors = discover_jobs(source, fetcher, args.max_details)
            jobs.extend(found)
            errors.extend(source_errors)
        experimentation_config = sources.get("experimentation_jobs", {})
        if args.skip_experimentation_jobs or not experimentation_config.get(
            "enabled", False
        ):
            experimentation_status = "Experimentation Jobs skipped"
        else:
            experimentation_found, experimentation_status = search_experimentation_jobs(
                experimentation_config,
                discovery,
                sources["user_agent"],
            )
            jobs.extend(experimentation_found)
        ba_config = sources.get("ba_jobs", {})
        if args.skip_ba or not ba_config.get("enabled", False):
            ba_status = "BA API skipped"
        else:
            ba_found, ba_status = search_ba_jobs(
                ba_config,
                sources["user_agent"],
            )
            jobs.extend(ba_found)
        if args.skip_brave:
            search_status = "Brave skipped by command option"
        elif args.initialize_brave:
            brave_jobs, search_status = bootstrap_queries(discovery)
            jobs.extend(brave_jobs)
        else:
            brave_jobs, search_status = search_once_daily(discovery)
            jobs.extend(brave_jobs)
        verified_jobs = []
        excluded_count = 0
        for candidate in [*jobs, *previous_jobs]:
            job = dict(candidate)
            job["application_deadline"] = extract_application_deadline(job)
            if not archive_reason(job, today, retention_days):
                job = verify_application(job, fetcher, today, discovery)
            if job_matches_preferences(job, discovery) and job.get("last_verified"):
                verified_jobs.append(job)
            elif candidate.get("id"):
                job.setdefault("link_archive_reason", "No eligible, verified employer posting")
                verified_jobs.append(job)
            else:
                excluded_count += 1
        jobs = verified_jobs
        mode = "Daily employer link check"

    if args.offline or args.reindex:
        excluded_count = 0
        for job in jobs:
            if not job.get("last_verified") or not job_matches_preferences(job, discovery):
                job.setdefault("link_archive_reason", "No eligible, verified employer posting")
    output = build_output(
        jobs,
        profile,
        mode,
        errors,
        discovery=discovery,
        excluded_count=excluded_count,
        search_status=search_status,
        experimentation_status=experimentation_status,
        ba_status=ba_status,
        previous_archived=previous_payload.get("archived_jobs", []),
        target_date=today,
    )
    if args.reindex:
        output["meta"]["generated_at"] = previous_meta.get("generated_at", output["meta"]["generated_at"])
        output["meta"]["preference_excluded_count"] = previous_meta.get("preference_excluded_count", 0)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {len(output['jobs'])} jobs to {args.output} ({output['meta']['mode']})."
    )
    if errors:
        print(f"Collector recorded {len(errors)} source warning(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
