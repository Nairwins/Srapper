"""
Vercel serverless API - serves scraped jobs from the gzip chunks in
`output/` (whatever run_scraper()/scrap.py produced), filtered and
ranked by whatever the caller asks for.

Single-file function at the project root (see vercel.json - it routes
every request straight to this file, no /api folder needed).

Deployed URL: https://srapper-bay.vercel.app/  (any path works, e.g.
also https://srapper-bay.vercel.app/jobs - see vercel.json routes)

Pure stdlib - no requirements.txt needed, nothing to install on
Vercel's build step.

--------------------------------------------------------------------
QUERY PARAMETERS
--------------------------------------------------------------------
q             free-text search (matched against job title + company).
              Results are RANKED by closeness to this text.
              REQUIRED unless `keywords` is given (400 error otherwise).
keywords      comma-separated skills. Only jobs holding at least one of
              them (in the title or the saved job keywords) are returned,
              most matches first, then newest; each job gets "matched".
              `q` is ignored when keywords are given.
company       optional, comma-separated list of whole company names
              (case, spaces and punctuation ignored: "Harmattan AI" = harmattan-ai),
              e.g. company=netflix,airbnb. Meta does not match Metaforms.
seniority     comma-separated list of: intern, junior, mid, senior
              (alias: exp, exp_lvl, experience, level)
remote_type   comma-separated list of: remote (fully), hybrid
country       comma-separated list, exact country/alias match against each
              job's location country (e.g. country=usa,germany)
remote        true  -> only remote jobs
              false -> only non-remote jobs
              (omit -> no filtering on remote status)
days          integer - only jobs posted within the last N days
amount        how many jobs to return. default 20, hard-capped at 100
              (alias: limit)
offset        how many matched jobs to skip before taking `amount`
              (for simple pagination). default 0

Example:
  /api/jobs?q=backend+engineer&seniority=mid,senior&country=usa&days=30&amount=15

--------------------------------------------------------------------
RESPONSE SHAPE
--------------------------------------------------------------------
{
  "filters": { ...normalized filters actually applied... },
  "total_matched": 137,
  "count": 15,
  "jobs": [ {...job...}, ... ]
}
"""

import difflib
import glob
import gzip
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from location_identity import country_codes, country_name, country_id
from scrappy.codes import keywords as skills
canonicalize_country = country_name

# ============================================================
# CONFIG
# ============================================================

# main.py lives at the project root already.
_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# Where to look for scraped output. Override with the JOBS_DATA_DIR
# env var if you keep it somewhere else (e.g. mounted storage / a
# different folder committed to the repo).
DATA_DIR = os.environ.get("JOBS_DATA_DIR", os.path.join(_PROJECT_ROOT, "output"))

DEFAULT_AMOUNT = 20
MAX_AMOUNT = 100

VALID_SENIORITY = {"intern", "junior", "mid", "senior"}
VALID_REMOTE_TYPES = {"remote", "hybrid"}

# ============================================================
# DATA LOADING (cached at module level - reused across warm
# invocations of the same serverless instance; a cold start just
# reloads it once).
# ============================================================

_cache = {"jobs": None, "signature": None}


def _data_signature():
    """Cheap fingerprint of what's on disk (paths + mtimes + sizes),
    so we only re-parse everything if the data actually changed."""
    paths = sorted(
        glob.glob(os.path.join(DATA_DIR, "**", "*.json.gz"), recursive=True)
        + glob.glob(os.path.join(DATA_DIR, "**", "*_jobs.json"), recursive=True)
    )
    sig = []
    for path in paths:
        try:
            stat = os.stat(path)
            sig.append((path, stat.st_mtime_ns, stat.st_size))
        except OSError:
            continue
    return tuple(sig)


def _load_one_file(path):
    try:
        if path.endswith(".gz"):
            with gzip.open(path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        else:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
    except (OSError, ValueError, gzip.BadGzipFile):
        return []

    if isinstance(data, list):
        return data
    return []


def load_jobs(force=False):
    """Load + cache every job from every gzip chunk (and any loose
    *_jobs.json left un-chunked) under DATA_DIR."""
    signature = _data_signature()

    if not force and _cache["jobs"] is not None and _cache["signature"] == signature:
        return _cache["jobs"]

    all_jobs = []
    for path in sorted(
        glob.glob(os.path.join(DATA_DIR, "**", "*.json.gz"), recursive=True)
        + glob.glob(os.path.join(DATA_DIR, "**", "*_jobs.json"), recursive=True)
    ):
        all_jobs.extend(_load_one_file(path))

    for job in all_jobs:  # the same few thousand words repeat in every job
        if isinstance(job, dict) and job.get("keywords"):
            job["keywords"] = [sys.intern(k) for k in job["keywords"]]

    _cache["jobs"] = all_jobs
    _cache["signature"] = signature
    return all_jobs


# ============================================================
# HELPERS
# ============================================================

def _split_csv(value):
    if not value:
        return []
    return [v.strip().lower() for v in value.split(",") if v.strip()]


def _normalize_days(date_value):
    """Job "date" fields are: an int (days ago), a Workday '30+'-style
    string, or None (unknown). Turn all of that into a plain int for
    filtering/sorting, treating unknown as "very old" so it never
    wins a recency sort or slips under a `days=` cutoff by accident."""
    if date_value is None:
        return 10_000
    if isinstance(date_value, int):
        return date_value
    if isinstance(date_value, str):
        match = re.match(r"^\s*(\d+)(\+?)", date_value)
        if match:  # "30+" is older than 30
            return int(match.group(1)) + bool(match.group(2))
    return 10_000


def _job_countries(job):
    locations = job.get("locations") or []
    if isinstance(locations, (dict, str)):
        locations = [locations]
    countries = []
    for loc in locations:
        # Scraped rows normally have one authoritative country field. Use the
        # cached exact lookup on this hot path instead of reparsing addresses.
        if (isinstance(loc, dict) and isinstance(loc.get("country"), str)
                and not (loc.get("country_code") or loc.get("countryCode") or loc.get("addressCountry"))):
            code = country_id(loc["country"])
            if code:
                countries.append(country_name(code).casefold())
        else:
            countries.extend(country_name(code).casefold() for code in country_codes(loc))
    return countries


def _company_key(name):
    return re.sub(r"[\W_]+", "", str(name or "").casefold())


def _matches_filters(job, filters):
    if filters["company"]:
        company = _company_key(job.get("company"))
        if not company or company not in {_company_key(c) for c in filters["company"]}:
            return False

    if filters["seniority"]:
        # "experience_level": the key in chunks scraped before the rename
        if (job.get("seniority") or job.get("experience_level") or "").lower() not in filters["seniority"]:
            return False

    if filters["remote_type"]:
        kind = job.get("remote_type") or ("remote" if job.get("remote") else None)
        if kind not in filters["remote_type"]:
            return False

    if filters["country"]:
        countries = _job_countries(job)
        if not set(filters["country"]).intersection(countries):
            return False

    if filters["remote"] is not None:
        if bool(job.get("remote")) != filters["remote"]:
            return False

    if filters["days"] is not None:
        if _normalize_days(job.get("date")) > filters["days"]:
            return False

    return True


def _relevance_score(job, query_tokens, query_lower):
    """How close a job is to the free-text query. Cheap and
    stdlib-only (difflib), not a real search engine, but good enough
    to surface the closest matches first."""
    title = (job.get("title") or "").lower()
    company = (job.get("company") or "").lower()

    title_ratio = difflib.SequenceMatcher(None, query_lower, title).ratio()

    title_tokens = set(re.findall(r"[a-z0-9]+", title))
    overlap = len(query_tokens & title_tokens)
    overlap_score = overlap / len(query_tokens) if query_tokens else 0.0

    company_bonus = 0.15 if company and company in query_lower else 0.0
    substring_bonus = 0.2 if query_lower and query_lower in title else 0.0

    return (0.5 * title_ratio) + (0.5 * overlap_score) + company_bonus + substring_bonus


def _parse_amount(raw, default=DEFAULT_AMOUNT):
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(1, min(value, MAX_AMOUNT))


def _parse_int(raw):
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _parse_bool(raw):
    if raw is None or raw == "":
        return None
    return raw.strip().lower() in ("1", "true", "yes", "y")


def _rank_by_keywords(jobs, wanted):
    """jobs holding any wanted keyword, most matches first then newest; each a copy with "matched" """
    terms = {k: v for k, v in skills.table().items() if v[0] in wanted}  # every spelling of the wanted ones
    for word in wanted:
        terms.setdefault(skills.key(word), (word, None))  # not in the database: still found in titles
    size = skills.longest(terms)
    firsts = {t.split()[0] for t in terms}

    found = []
    for job in jobs:
        hits = set(job.get("keywords") or [])
        title = job.get("title") or ""
        if not firsts.isdisjoint(skills.words(title)):  # cheap test before the full one
            hits.update(skills.extract(title, terms, size))
        matched = [w for w in wanted if w in hits]
        if matched:
            found.append((-len(matched), _normalize_days(job.get("date")), matched, job))
    found.sort(key=lambda row: row[:2])
    return [(matched, job) for _count, _days, matched, job in found]


# ============================================================
# CORE: filter + rank + paginate
# ============================================================

def get_jobs(params):
    """params: dict of single string values (already flattened from
    parse_qs). Returns (response_dict)."""

    q_raw = (params.get("q") or "").strip()
    wanted = list(dict.fromkeys(skills.canonical(w) for w in (params.get("keywords") or "").split(",") if skills.key(w)))
    if not q_raw and not wanted:
        raise ValueError("Missing required parameter 'q' - a search query is required.")

    seniority_raw = next((params[k] for k in ("seniority", "exp", "exp_lvl", "experience", "level") if params.get(k)), None)
    remote_types = _split_csv(params.get("remote_type"))
    if set(remote_types) - VALID_REMOTE_TYPES:
        raise ValueError("remote_type must be remote and/or hybrid")

    filters = {
        "q": q_raw,
        "company": _split_csv(params.get("company")),
        "seniority": [e for e in _split_csv(seniority_raw) if e in VALID_SENIORITY],
        "remote_type": remote_types,
        "country": [canonicalize_country(c).casefold() for c in _split_csv(params.get("country"))],
        "remote": _parse_bool(params.get("remote")),
        "days": _parse_int(params.get("days")),
    }

    amount = _parse_amount(params.get("amount") or params.get("limit"))
    offset = max(0, _parse_int(params.get("offset")) or 0)

    jobs = load_jobs()
    matched = [job for job in jobs if _matches_filters(job, filters)]

    if wanted:
        ranked = _rank_by_keywords(matched, wanted)
        matched = [job for _, job in ranked]
    elif filters["q"]:
        query_lower = filters["q"].lower()
        query_tokens = set(re.findall(r"[a-z0-9]+", query_lower))
        matched.sort(
            key=lambda job: (
                -_relevance_score(job, query_tokens, query_lower),
                _normalize_days(job.get("date")),
            )
        )
    else:
        matched.sort(key=lambda job: _normalize_days(job.get("date")))

    page = matched[offset: offset + amount]
    if wanted:
        page = [{**job, "matched": hits} for hits, job in ranked[offset: offset + amount]]

    return {
        "filters": {
            "q": filters["q"] or None,
            "keywords": wanted or None,
            "company": filters["company"] or None,
            "seniority": filters["seniority"] or None,
            "remote_type": filters["remote_type"] or None,
            "country": filters["country"] or None,
            "remote": filters["remote"],
            "days": filters["days"],
            "amount": amount,
            "offset": offset,
        },
        "total_matched": len(matched),
        "count": len(page),
        "jobs": page,
    }


# ============================================================
# VERCEL HANDLER
# ============================================================

class handler(BaseHTTPRequestHandler):

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        try:
            parsed = urlparse(self.path)
            raw_params = parse_qs(parsed.query)
            params = {k: v[0] for k, v in raw_params.items() if v}

            response = get_jobs(params)
            self._send_json(200, response)

        except ValueError as e:
            self._send_json(400, {"error": str(e)})

        except Exception as e:  # noqa: BLE001 - always want JSON back, never a raw 500 page
            self._send_json(500, {"error": str(e)})

