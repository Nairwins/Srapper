"""HiringThing, which also runs the boards of about 55 payroll companies under their own domains
(acme.prismhr-hire.com, acme.oasisrecruit.com...): an entry names the whole host."""
import html
import json
import re
import threading
import time

from . import boards, net

NAME = "HIRINGTHING"
TENANTS_FILE = "data/hiringthing.json"
load_tenants = boards.load_named
TIME_LIMIT = 3 * 60 * 60  # listing and descriptions together
WORKERS = 10
RATE = 8  # requests per second over all those domains: they are one service
CARD = re.compile(r'<div[^>]*class="[^"]*\bjob-container\b[^"]*"')
LINK = re.compile(r'href="(/job/(\d+)[^"?#]*)"')
TITLE = re.compile(r"<h2[^>]*>(.*?)</h2>", re.S)
PLACE = re.compile(r'class="[^"]*\bjob-location\b[^"]*"[^>]*>(.*?)</div>', re.S)
FILTERS = re.compile(r'<[^>]*JobFiltersContainer[^>]*>')
PROPS = re.compile(r'data-react-props="([^"]*)"')
COUNTRY = re.compile(r"'addressCountry': '([A-Z]{2})'")
CITY = re.compile(r"""'addressLocality': (?:'([^']+)'|"([^"]+)")""")
_lock, _next = threading.Lock(), [0.0]


def _get(url):
    with _lock:
        now = time.monotonic()
        start = max(now, _next[0])
        _next[0] = start + 1 / RATE
    time.sleep(start - now)
    return net.get(url, allow_redirects=False)


def fetch_jobs(tenant_info, offset=0):
    host = tenant_info["token"]
    try:
        answer = _get(f"https://{host}/")
        if answer.is_redirect:  # an unknown board goes to the provider's own site
            target = answer.headers["Location"]
            raise (boards.Gone if "//www." in target else RuntimeError)(f"sent to {target}")
        page = answer.text
        filters = FILTERS.search(page)
        if not filters:
            raise RuntimeError("no job list on the page")
        props = PROPS.search(filters.group(0))
        remote = {str(i) for i in json.loads(html.unescape(props.group(1))).get("remotePositions") or []} if props else set()
        jobs = {}
        for card in CARD.split(page)[1:]:
            link, title = LINK.search(card), TITLE.search(card)
            if not link or not title:
                continue
            place = PLACE.search(card)
            jobs.setdefault(link.group(2), boards.make_job(
                tenant_info["label"], boards.plain(title.group(1)), f"https://{host}{link.group(1)}", None,
                boards.plain(place.group(1)) if place else "", "remote" if link.group(2) in remote else None))
        return boards.result(list(jobs.values()), len(jobs))
    except Exception as e:
        return boards.failed_strict(e)


def _description(job):
    for block in boards.LD_JSON.findall(_get(job["url"]).text):
        data = json.loads(block, strict=False)
        if data.get("@type") == "JobPosting":
            job["date"] = boards.days_since(data.get("datePosted"))
            place = str(data.get("jobLocation"))  # a printed Python dict
            country, city = COUNTRY.search(place), CITY.search(place)
            if country:
                job["locations"] = [{"country": country.group(1), **({"city": city.group(1) or city.group(2)} if city else {})}]
            return boards.plain(data.get("description"))
    raise ValueError("no job details on the page")


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME, WORKERS)
