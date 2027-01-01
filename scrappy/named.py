"""Places and JobPosting blocks, shared by the platforms outside the US."""
import json
import re

from location_identity import country_id
from . import boards
from .codes.date import days_since

# country names in German and Dutch that location_identity does not know
OTHER_NAMES = {"niederlande": "NL", "nederland": "NL", "belgien": "BE", "belgië": "BE", "frankreich": "FR",
               "italien": "IT", "spanien": "ES", "polen": "PL", "tschechien": "CZ", "ungarn": "HU",
               "rumänien": "RO", "türkei": "TR", "dänemark": "DK", "schweden": "SE", "norwegen": "NO",
               "vereinigte staaten": "US", "vereinigtes königreich": "GB", "großbritannien": "GB",
               "luxemburg": "LU", "kroatien": "HR", "slowakei": "SK", "slowenien": "SI", "griechenland": "GR",
               "duitsland": "DE", "bulgarien": "BG", "irland": "IE", "finnland": "FI"}


CHINA = re.compile("北京|天津|上海|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|河南|湖北|湖南|广东|海南|四川|"
                   "贵州|云南|陕西|甘肃|青海|内蒙古|广西|西藏|宁夏|新疆|中国|全国")


def failed(error, offset=0):
    """A company whose first page answered exists: only that page can say "not_found"."""
    out = boards.failed_strict(error)
    return {**out, "error": f"{type(error).__name__}: {error}",
            "error_type": "other" if offset else out["error_type"]}


def text(value):
    return " ".join(value.split()) if isinstance(value, str) and value.strip(" -") else ""


def set_places(job, places):
    """places: [(city, region, country name or code)]"""
    found = []
    for city, region, country in places:
        if isinstance(country, dict):  # schema.org Country
            country = country.get("name")
        city, region, country = text(city), text(region), text(country)
        if city.lower() == "remote":
            city = ""
            job["remote"], job["remote_type"] = True, "remote"
        code = (country_id(country) or OTHER_NAMES.get(country.lower())) if country else None
        if code:
            entry = {"country": code, **({"city": city or region} if city or region else {})}
        else:
            entry = {"city": boards.join(city, region, country)}
        if (code or entry["city"]) and entry not in found:
            found.append(entry)
    if found:
        job["locations"] = found


def chinese_place(name):
    """'安徽省·芜湖市' -> a set_places entry: the province, or a country's own name, comes first"""
    parts = [p for p in re.split(r"[·,/\-\s]+", name or "") if p]
    if not parts:
        return None, None, None
    if CHINA.match(parts[0]):
        return name, None, "CN"
    return (name, None, parts[0]) if country_id(parts[0]) else (name, None, None)


def posting(page):
    """The JobPosting block of a page, also inside a list or a @graph."""
    for block in boards.LD_JSON.findall(page):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else data.get("@graph") or [data]:
            if isinstance(item, dict) and "JobPosting" in (item.get("@type") or ""):
                return item
    return None


def posting_places(data):
    places = data.get("jobLocation") or []
    addresses = [p.get("address") for p in (places if isinstance(places, list) else [places]) if isinstance(p, dict)]
    return [(a.get("addressLocality") or a.get("streetAddress"), a.get("addressRegion"), a.get("addressCountry"))
            if isinstance(a, dict) else (a, None, None) for a in addresses if a]


def from_posting(job):
    """Description of a job from its own page, which also gives the date and place the list left out."""
    data = posting(boards.get(job["url"]).text)
    if data is None:
        raise ValueError("no job details on the page")
    return fill(job, data)


def fill(job, data):
    if job.get("date") is None:
        job["date"] = days_since(data.get("datePosted"))
    if not any(l.get("country") for l in job.get("locations") or []):
        set_places(job, posting_places(data))
    if "TELECOMMUTE" in str(data.get("jobLocationType")) and not job.get("remote_type"):
        job["remote"], job["remote_type"] = True, "remote"
    return boards.plain(re.sub(r"&lt;", "<", str(data.get("description") or "")))
