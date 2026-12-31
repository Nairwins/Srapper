import re

from . import boards, net
from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import canonicalize_country, canonicalize_city, extract_locations as _geoloc_extract_locations


# ============================================================
# CONFIG
# ============================================================

NAME = "RECRUITEE"
TENANTS_FILE = "data/recruitee.json"
load_tenants = boards.load_slugs

BASE_URL = "https://{host}/api/offers/"
JOB_URL = "https://{token}.recruitee.com/o/{slug}"


# ============================================================
# ISO 3166-1 ALPHA-2 -> COUNTRY NAME
# ============================================================
# Recruitee's structured locations give a reliable country_code (e.g.
# "DE", "PL") but not a spelled-out name, so it needs converting
# before it means anything to canonicalize_country() or lines up with
# what the other scrapers produce for the same country. Not
# exhaustive - just common business/tech geography - an unmapped code
# is left as-is (still usable, just not spelled out).

_ISO_ALPHA2_TO_COUNTRY = {
    "US": "United States", "GB": "United Kingdom", "CA": "Canada",
    "DE": "Germany", "FR": "France", "NL": "Netherlands", "IE": "Ireland",
    "ES": "Spain", "IT": "Italy", "PT": "Portugal", "BE": "Belgium",
    "AT": "Austria", "CH": "Switzerland", "SE": "Sweden", "NO": "Norway",
    "DK": "Denmark", "FI": "Finland", "PL": "Poland", "CZ": "Czech Republic",
    "RO": "Romania", "HU": "Hungary", "GR": "Greece", "BG": "Bulgaria",
    "HR": "Croatia", "SK": "Slovakia", "SI": "Slovenia", "LT": "Lithuania",
    "LV": "Latvia", "EE": "Estonia", "UA": "Ukraine", "IS": "Iceland",
    "LU": "Luxembourg", "MT": "Malta", "CY": "Cyprus",
    "IN": "India", "CN": "China", "JP": "Japan", "KR": "South Korea",
    "SG": "Singapore", "HK": "Hong Kong", "TW": "Taiwan", "PH": "Philippines",
    "ID": "Indonesia", "VN": "Vietnam", "TH": "Thailand", "MY": "Malaysia",
    "PK": "Pakistan", "BD": "Bangladesh",
    "AU": "Australia", "NZ": "New Zealand",
    "BR": "Brazil", "MX": "Mexico", "AR": "Argentina", "CL": "Chile",
    "CO": "Colombia", "PE": "Peru", "UY": "Uruguay",
    "IL": "Israel", "AE": "United Arab Emirates", "SA": "Saudi Arabia",
    "TR": "Turkey", "EG": "Egypt", "ZA": "South Africa", "NG": "Nigeria",
    "KE": "Kenya", "MA": "Morocco",
    "RU": "Russia",
}


def _country_name_from_code(code):
    if not code:
        return None
    return _ISO_ALPHA2_TO_COUNTRY.get(code.strip().upper(), code)


# ============================================================
# PARSE - dates
# ============================================================

_RECRUITEE_TIMESTAMP_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})\s*UTC$",
    re.IGNORECASE
)


def _normalize_timestamp(raw):
    if not raw:
        return None

    match = _RECRUITEE_TIMESTAMP_RE.match(raw.strip())
    if match:
        return f"{match.group(1)}T{match.group(2)}+00:00"

    return raw  # unrecognized shape - pass through as-is, same as before


# ============================================================
# PARSE - locations
# ============================================================

def _location_entry_from_fields(d):
    """Build one {country, city} entry from a dict that carries direct
    "city"/"country"/"country_code" keys - true of both an entry in
    the "locations" array and the offer's own top-level fields.

    Real responses from Recruitee's public offers endpoint (confirmed
    against a live tenant) give these as clean, separate fields - no
    positional address-string parsing needed. One wrinkle: "country"
    can come back in the company's own locale rather than English
    (e.g. "Nederland" instead of "Netherlands" for a Dutch account),
    so country_code (locale-independent, ISO 3166-1 alpha-2) is
    preferred whenever present, and only the raw "country" text is
    used as a fallback when there's no code to work from."""
    if not d or not isinstance(d, dict):
        return None

    country_code = d.get("country_code")
    country = _country_name_from_code(country_code) if country_code else d.get("country")
    city = d.get("city")

    if not country and not city:
        return None

    entry = {}
    if country:
        entry["country"] = canonicalize_country(country)
    if city:
        entry["city"] = canonicalize_city(city)

    return entry or None


def _extract_locations(offer):
    # Prefer the structured "locations" array - definitive, ATS-
    # provided geography, one entry per posted location.
    structured = offer.get("locations")
    if isinstance(structured, list) and structured:
        entries = []
        for loc in structured:
            entry = _location_entry_from_fields(loc)
            if entry and entry not in entries:
                entries.append(entry)
        if entries:
            return entries

    # Fallback: the offer's own top-level city/country/country_code
    # fields (present even when "locations" is empty on some accounts).
    top_level_entry = _location_entry_from_fields(offer)
    if top_level_entry:
        return [top_level_entry]

    # Last resort: only a free-text "location" display string - run
    # that through geoloc's main detection path, same as Lever/
    # Greenhouse's free-text locations.
    location_text = offer.get("location")
    if location_text:
        return _geoloc_extract_locations([location_text])

    return []


# ============================================================
# PARSE - full job
# ============================================================

def _is_job_offer(offer):
    """The "offers" list also contains talent pools, which share the
    same object shape - only the "kind" field tells them apart. Stay
    permissive when a field is absent entirely rather than dropping
    everything, in case an account's response omits it. Also skip
    anything explicitly not "published" (confirmed present as a
    "status" field on live responses) - defensive belt-and-suspenders
    even though the public endpoint should only be listing published
    offers already."""
    kind = offer.get("kind")
    if kind is not None and kind != "job":
        return False

    status = offer.get("status")
    if status is not None and status != "published":
        return False

    return True


def _parse_job(offer, token):
    """Turn a raw Recruitee offer into our clean job shape."""
    title = offer.get("title")
    slug = offer.get("slug")
    company = offer.get("company_name") or token

    job_url = offer.get("careers_url") or offer.get("careers_apply_url")
    if not job_url and slug:
        job_url = JOB_URL.format(token=token, slug=slug)

    location_text = offer.get("location")
    remote_flag = offer.get("remote")

    if isinstance(remote_flag, bool):
        remote = is_remote(location_text, title, ats_remote_flag=remote_flag)
    else:
        remote = is_remote(location_text, title)

    parsed = {
        "company": company,
        "title": title,
        "url": job_url,
        "date": days_since(_normalize_timestamp(offer.get("published_at") or offer.get("created_at"))),
        "seniority": extract_experience_level(title),
        "remote": remote,
    }

    # Recruitee has one flag per workplace type
    stated = next((t for t in ("remote", "hybrid", "on_site") if offer.get(t) is True), None)
    set_remote_type(parsed, stated, location_text, title)

    locations = _extract_locations(offer)
    if locations:
        parsed["locations"] = locations


    keywords = extract_keywords(" ".join([title or ""] + [offer.get(k) or "" for k in ("description", "requirements")]))  # the text itself is not saved
    if keywords:
        parsed["keywords"] = keywords

    return parsed


# ============================================================
# FETCH JOBS (one call returns the whole board)
# ============================================================

def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    host = token if "." in token else f"{token}.recruitee.com"  # some boards only answer on their own domain
    try:
        data = net.get(BASE_URL.format(host=host), headers={"Accept": "application/json"}).json()["offers"]
    except Exception as e:
        return boards.failed(e)
    jobs = [_parse_job(offer, token) for offer in data if _is_job_offer(offer)]
    return boards.result(jobs, len(jobs))
