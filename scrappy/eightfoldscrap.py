"""Eightfold careers sites. A board answers one of two public APIs: /api/pcsx/search
(most of them) or the older /api/apply/v2/jobs. Both give 10 jobs a page, whatever is asked."""
import json
import time
from urllib.parse import urlparse

import requests

from . import boards, net

NAME = "EIGHTFOLD"
TENANTS_FILE = "data/eightfold.json"  # "host|the company domain its API asks for|company"
TIME_LIMIT = int(4.5 * 60 * 60)  # listing and descriptions together
WORKERS = 8
SITE = "eightfold.ai"
net.RATE[SITE] = 2.5  # all boards together: faster, it answers 429, then 405 to everything for some minutes
REST = 5 * 60
PAGES = 10  # per call
API = {}  # host in the job urls -> (host, domain) of the API, for the descriptions


def load_tenants(path):
    with open(path, "r", encoding="utf-8") as f:
        rows = [s.split("|") for s in json.load(f)]
    return [{"key": host, "label": name, "token": host, "domain": domain} for host, domain, name in rows]


def _get(host, path, **params):
    """Paced for Eightfold as a whole: the companies' own hosts are the same servers."""
    site = net._site(SITE)
    for last in (False, True):
        if not host.endswith(SITE):
            net._wait(site, SITE)
        try:
            return boards.get(f"https://{host}{path}", **params).json()
        except requests.HTTPError as e:
            if e.response.status_code != 405 or last:
                raise
            with site.lock:  # too many requests: every board waits
                site.next = max(site.next, time.monotonic() + REST)


def _page(tenant, start):
    """-> (positions, total)"""
    host, params = tenant["token"], {"domain": tenant["domain"], "query": "", "location": "",
                                     "start": start}
    if not tenant.get("old"):
        try:
            data = _get(host, "/api/pcsx/search", sort_by="timestamp", **params)["data"]
            return data["positions"], data.get("count") or 0
        except requests.HTTPError as e:
            if e.response.status_code != 403 or "PCSX" not in e.response.text:
                raise
            tenant["old"] = True  # "PCSX is not enabled": this board has the older API
    data = _get(host, "/api/apply/v2/jobs", num=10, sort_by="timestamp", **params)
    return data["positions"], data.get("count") or 0


def _place(text):
    """'Berlin, BE, DE' or 'IL,US' -> country and city"""
    parts = [p.strip() for p in text.split(",")]
    if len(parts[-1]) != 2 or not parts[-1].isalpha():
        return None
    return {"country": parts[-1].upper(), **({"city": parts[0]} if len(parts) > 2 else {})}


def _parse(tenant, j):
    url = j.get("canonicalPositionUrl") or f"https://{tenant['token']}/careers/job/{j['id']}"
    API[urlparse(url).hostname] = (tenant["token"], tenant["domain"])
    raw = j.get("locations") or [j.get("location") or ""]
    stated = j.get("workLocationOption") or j.get("work_location_option") or ""
    job = boards.make_job(tenant["label"], (j.get("name") or "").strip(), url,
                          (j.get("postedTs") or j.get("t_create") or 0) * 1000, "; ".join(raw),
                          "remote" if stated.startswith("remote") else stated)
    places = [_place(p) for p in j.get("standardizedLocations") or []]
    places = [p for i, p in enumerate(places) if p and p not in places[:i]]
    if places:
        job["locations"] = places
    return job


def fetch_jobs(tenant_info, offset=0):
    jobs, total = [], None
    try:
        for _ in range(PAGES):
            rows, total = _page(tenant_info, offset)
            jobs += [_parse(tenant_info, j) for j in rows]
            offset += len(rows)
            if not rows or offset >= total:
                return boards.result(jobs, total)
    except Exception as e:
        if not jobs:
            return boards.failed(e)
        # the next call asks for the page that failed again
    return boards.result(jobs, total, False, offset)


def _description(job):
    url = urlparse(job["url"])
    host, domain = API[url.hostname]
    return _get(host, "/api/pcsx/position_details", domain=domain, hl="en",
                position_id=url.path.rstrip("/").rsplit("/", 1)[1])["data"]["jobDescription"]


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME, workers=6)
