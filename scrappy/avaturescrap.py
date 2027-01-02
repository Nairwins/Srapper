"""Avature career portals. The search page lists the jobs a few at a time; date, place and
text are on each job's page. robots.txt is checked on every run.

data/avature.json: "search page url|Company"
"""
import html
import json
import re
from datetime import datetime

from . import boards, net
from .sitesscrap import allowed, posting

NAME = "AVATURE"
TENANTS_FILE = "data/avature.json"
TIME_LIMIT = 3 * 60 * 60  # listing and descriptions together
WORKERS = 10
RATE = 4
RESULT = re.compile(r'<(?:article|div) class="article article--result.*?(?=<(?:article|div) class="article article--result|</body>)', re.S)
LINK = re.compile(r'<h3.*?<a[^>]*href="([^"]*/JobDetail/[^"?]+)[^"]*"[^>]*>(.*?)</a>', re.S)
NEXT = re.compile(r"(\w+RecordsPerPage)=(\d+)&(?:amp;)?(\w+Offset)=\d+")
FIELD = re.compile(r'class="article__content__view__field__label"\s*>(.*?)</div>\s*<div class="article__content__view__field__value">(.*?)</div>', re.S)
DAY = re.compile(r"\b(\d{1,2}-[A-Z][a-z]{2}-\d{4})\b")


def load_tenants(path):
    with open(path, encoding="utf-8") as f:
        rows = [s.split("|") for s in json.load(f)]
    for url, _ in rows:
        net.RATE.setdefault(net.site_name(url), RATE)
    return [{"key": url, "label": name, "token": url} for url, name in rows]


def _day(text):
    found = DAY.search(text or "")
    return datetime.strptime(found[1], "%d-%b-%Y").date().isoformat() if found else None


def _place(block):
    """The marked location, or the first line under the title."""
    found = (re.search(r'class="[^"]*location"[^>]*>(.*?)</span>', block, re.S)
             or re.search(r'__subtitle">\s*<span[^>]*>(.*?)</span>', block, re.S))
    place = boards.plain(found[1]) if found else ""
    return "" if re.search(r"(?i)multiple|various|^\d+ locations|req|job id", place) else place


def fetch_jobs(tenant_info, offset=0):
    """offset counts jobs; the page size is the site's own"""
    url = tenant_info["token"]
    try:
        if not allowed(url):
            raise net.Blocked("robots.txt forbids the search page")
        size, names = tenant_info.get("paging") or (0, None)
        page = boards.get(f"{url}/?{names[0]}={size}&{names[1]}={offset}" if offset else url).text
        jobs = []
        for block in RESULT.findall(page):
            link = LINK.search(block)
            if link:
                jobs.append(boards.make_job(tenant_info["label"], boards.plain(link[2]), html.unescape(link[1]),
                                            _day(block), _place(block)))
        seen = tenant_info.setdefault("seen", set())
        new = [j for j in jobs if j["url"] not in seen]
        seen.update(j["url"] for j in new)
        paging = NEXT.search(page)
        if paging and not offset:
            tenant_info["paging"] = int(paging[2]), (paging[1], paging[3])
        done = not new or not (offset or paging)
        return boards.result(new, None, done, None if done else offset + len(jobs))
    except Exception as e:
        return boards.failed(e)


def _description(job):
    page = boards.get(job["url"]).text
    fields = {boards.plain(k).strip(": ").lower(): boards.plain(v) for k, v in FIELD.findall(page)}
    data = posting(page) or {}
    if job.get("date") is None:
        day = next((_day(v) for k, v in fields.items() if "post" in k and _day(v)), None) or data.get("datePosted")
        if day:
            job["date"] = boards.days_since(day)
    if not job.get("locations"):
        place = next((v for k, v in fields.items() if re.match(r"(location|city|country|ort)", k) and v), None)
        found = boards.extract_locations([place]) if place else []
        if found:
            job["locations"] = found
    return boards.plain(html.unescape(data.get("description") or "")) or " ".join(
        boards.plain(v) for v in re.findall(r'class="article__content__view__field__value">(.*?)</div>', page, re.S))


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME, workers=8)
