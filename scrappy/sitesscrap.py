"""Companies on their own career site: job pages listed in a sitemap, details in
each page's schema.org JobPosting block. robots.txt is checked on every run.

data/sites.json: {"company", "sitemap", "jobs"}; jobs = regular expression a job url matches
(a group in it is the job's number: one language per job). "public": [old, new] mends the
urls of a sitemap that names the wrong host. "rate": pages a second, for a site that answers 429 to RATE.
"""
import gzip
import html
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlsplit

import requests

from . import boards, net

NAME = "SITES"
TENANTS_FILE = "data/sites.json"
TIME_LIMIT = 4 * 60 * 60  # for all the companies
WORKERS = 40              # companies at the same time; net.py paces each site
PAGE = 100
RATE = 2                  # pages a second of one site; several answer 429 to more
LOC = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?\s*</loc>", re.S)
_robots, _urls, _lock = {}, {}, threading.Lock()


def load_tenants(path):
    boards.extract_keywords("")  # read skills.db once, not once per thread
    with open(path, encoding="utf-8") as f:
        sites = json.load(f)
    for s in sites:
        net.RATE.setdefault(net.site_name(s["sitemap"]), s.get("rate", RATE))
    return [{"key": s["company"], "label": s["company"], **s} for s in sites]


# ------------------------------------------------------------
# robots.txt
# ------------------------------------------------------------

def _rules(text):
    """[(length, allowed, pattern)] of the group naming us, else of "*"."""
    groups, agents, open_group = {}, [], False
    for line in text.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            agents = agents + [value.lower()] if open_group else [value.lower()]
            open_group = True
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow"):
            open_group = False
            for agent in agents:
                if value:
                    pattern = re.escape(value).replace(r"\*", ".*")
                    pattern = pattern[:-2] + "$" if pattern.endswith(r"\$") else pattern
                    groups[agent].append((len(value), key == "allow", re.compile(pattern)))
    return groups.get("srapper", groups.get("*", []))


def allowed(url):
    """What the site's robots.txt says; a site that hides it from us is a no."""
    parts = urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    if root not in _robots:
        try:
            _robots[root] = _rules(boards.get(root + "/robots.txt").text)
        except requests.HTTPError as e:
            _robots[root] = [(1, False, re.compile("/"))] if e.response.status_code in (401, 403) else []
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    best = (0, True)
    for length, allow, pattern in _robots[root]:
        if pattern.match(path):
            best = max(best, (length, allow))
    return best[1]


# ------------------------------------------------------------
# sitemap and job pages
# ------------------------------------------------------------

def sitemap(url, depth=2):
    """Every page url of a sitemap, or of a sitemap of sitemaps."""
    data = boards.get(url).content
    text = (gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data).decode("utf-8", "replace")
    found = [html.unescape(u) for u in LOC.findall(text)]
    if "<sitemapindex" not in text or not depth:
        return found
    pages = []
    for child in found:
        try:
            pages += sitemap(child, depth - 1)
        except requests.HTTPError:
            pass  # a part that is closed or gone does not hide the others
    return pages


def _postings(data):
    if isinstance(data, list):
        for item in data:
            yield from _postings(item)
    elif isinstance(data, dict):
        kind = data.get("@type")
        if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
            yield data
        yield from _postings(data.get("@graph"))


def _microdata(page):
    """The same facts written as itemprop attributes, the SuccessFactors way."""
    start = page.find("schema.org/JobPosting")
    title = re.search(r'itemprop="title"[^>]*>(.*?)</', page, re.S)
    if start < 0 or not title:
        return None
    facts = re.findall(r'itemprop="(datePosted|streetAddress|addressLocality|addressCountry)"[^>]*?content="([^"]*)"', page)
    posted = next((v for k, v in facts if k == "datePosted"), "")
    try:
        posted = datetime.strptime(posted, "%a %b %d %H:%M:%S %Z %Y").date().isoformat()
    except ValueError:
        pass
    text = page.partition('itemprop="description"')[2][:30_000]
    return {"title": html.unescape(title[1]), "datePosted": posted, "description": text.partition(">")[2],
            "jobLocation": [_split(html.unescape(v)) for k, v in facts if k == "streetAddress"]}


def _split(place):
    """"Goteborg, SE, 417 15": the last two capital letters are the country."""
    parts = [p.strip() for p in place.split(",")]
    code = next((p for p in reversed(parts[1:]) if re.fullmatch("[A-Z]{2}", p)), None)
    return {"address": {"addressLocality": parts[0], "addressCountry": code}} if code else place


def posting(page):
    """The JobPosting of a job page, or None."""
    for block in boards.LD_JSON.findall(page):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        for found in _postings(data):
            return found
    return _microdata(page)


def _name(value):
    if isinstance(value, dict):
        value = value.get("name")
    if isinstance(value, list):
        value = value[0] if value else None
    return html.unescape(str(value)).strip() if value else ""


def _places(data):
    places = data.get("jobLocation") or []
    for place in places if isinstance(places, list) else [places]:
        if not isinstance(place, dict):
            yield "", "", str(place)
            continue
        address = place.get("address") or {}
        if isinstance(address, list):
            address = address[0] if address else {}
        if not isinstance(address, dict):
            yield "", "", str(address)
            continue
        city, region, country = (_name(address.get(k)) for k in
                                 ("addressLocality", "addressRegion", "addressCountry"))
        yield city, country, boards.join(city, region, country) or _name(place)


def _day(value):
    """2026-12-1 and 2026-12-01T00:00:00.000+0000 as 2026-12-01."""
    found = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(value or ""))
    return "{}-{:0>2}-{:0>2}".format(*found.groups()) if found else None


def parse(company, url, data):
    places = list(_places(data))
    kind = str(data.get("jobLocationType") or "").upper()
    text = " ".join(boards.plain(data[k]) for k in ("description", "responsibilities", "qualifications", "skills")
                    if isinstance(data.get(k), str))
    job = boards.make_job(company, boards.plain(_name(data.get("title"))), url, _day(data.get("datePosted")),
                          places[0][2] if places else "", "remote" if "TELECOMMUTE" in kind else None, text)
    found = []
    for city, country, raw in places:
        entry = {"country": country.upper()} if re.fullmatch(r"[A-Za-z]{2}", country) else None
        if entry and city:
            entry["city"] = city
        for x in [entry] if entry else boards.extract_locations([raw]) if raw else []:
            if x not in found:
                found.append(x)
    if found:
        job["locations"] = found
    return job


def job_urls(tenant):
    key = tenant["key"]
    if key not in _urls:
        pattern = re.compile(tenant["jobs"])
        if not allowed(tenant["sitemap"]):
            raise net.Blocked("robots.txt forbids the sitemap")
        old, new = tenant.get("public") or ("", "")
        urls = {}
        for url in sitemap(tenant["sitemap"]):
            found = pattern.search(url)
            if found:
                urls.setdefault(found[1] if pattern.groups else url, url.replace(old, new) if old else url)
        urls = list(dict.fromkeys(urls.values()))
        kept = [u for u in urls if allowed(u)]
        if urls and not kept:
            raise net.Blocked("robots.txt forbids the job pages")
        _urls[key] = kept
    return _urls[key]


def _read(company, url, broken):
    if len(broken) >= 10:
        raise RuntimeError("too many job pages fail")  # a site out of order would take hours
    try:
        data = posting(net.get(url, tries=2).text)
    except requests.HTTPError as e:
        if e.response.status_code in (404, 410):
            return None  # closed since the sitemap was written
        raise
    except RuntimeError:
        broken.append(url)
        return None  # one page out of order does not lose the others
    return parse(company, url, data) if data and data.get("title") else None


def fetch_jobs(tenant_info, offset=0):
    try:
        urls, broken = job_urls(tenant_info), []
        with ThreadPoolExecutor(8) as pool:
            jobs = list(pool.map(lambda u: _read(tenant_info["company"], u, broken), urls[offset:offset + PAGE]))
        jobs = [j for j in jobs if j]
        if urls and not jobs and not offset:
            return {**boards.failed("no JobPosting on the job pages"), "error_type": "other"}
        done = offset + PAGE >= len(urls)
        return boards.result(jobs, len(urls), done, None if done else offset + PAGE)
    except Exception as e:
        return boards.failed(e)
