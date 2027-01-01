import re
import threading
import time
from urllib.parse import urlsplit

import requests

from . import boards, named

NAME = "BITE"
TENANTS_FILE = "data/bite.json"  # "host|Company"
WORKERS = 8
RATE = 6  # requests per second: every host is the same BITE servers
PAGE = 40
load_tenants = boards.load_named
_lock, _next, _sites = threading.Lock(), [0.0], {}


def _get(url):
    with _lock:
        start = _next[0] = max(time.monotonic(), _next[0]) + 1 / RATE
    time.sleep(max(0, start - time.monotonic()))
    return boards.get(url)


def _postings(host):
    answer = _get(f"https://{host}/sitemap.xml.gz")
    if urlsplit(answer.url).hostname != host:
        raise boards.Gone("moved to " + answer.url)
    if "<urlset" not in answer.text:
        raise RuntimeError("no sitemap")
    urls = re.findall(r"<loc>\s*(https://[^<\s]+/jobposting/[0-9a-f]{40})/?\s*</loc>", answer.text)
    return sorted({u for u in urls if urlsplit(u).hostname == host})


def fetch_jobs(tenant_info, offset=0):
    """The sitemap gives no titles, so each posting page is read."""
    host = tenant_info["token"]
    try:
        if not offset:
            boards.check_robots(host)
            _sites[host] = _postings(host)
        urls, jobs = _sites[host], []
        for url in urls[offset:offset + PAGE]:
            try:
                data = named.posting(_get(url).text)
            except requests.HTTPError as e:
                if e.response.status_code in (404, 410):
                    continue
                raise
            title = named.text((data or {}).get("title"))
            if not title:
                continue
            job = boards.make_job(tenant_info["label"], title, url, data.get("datePosted"), "",
                                  "remote" if "TELECOMMUTE" in str(data.get("jobLocationType")) else None,
                                  boards.plain(str(data.get("description") or "")))
            named.set_places(job, named.posting_places(data))
            jobs.append(job)
        done = offset + PAGE >= len(urls)
        if done:
            _sites.pop(host)
        return boards.result(jobs, len(urls), done, None if done else offset + PAGE)
    except Exception as e:
        return named.failed(e, offset)
