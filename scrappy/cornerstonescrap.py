"""Cornerstone (csod.com) career sites: the page gives every visitor the token of its own search."""
import datetime
import re
import threading
import time

from . import boards, net

NAME = "CORNERSTONE"
TENANTS_FILE = "data/cornerstone.json"  # "tenant|site number|Company"
load_tenants = boards.load_ids
net.RATE["csod.com"] = 2
CRAWL_DELAY = 10  # robots.txt of the career sites; the search is on another host
PAGE = 100
DATE = re.compile(r"\D*(\d{1,4})\D+(\d{1,2})\D+(\d{1,4})\D*")
_next, _lock = {}, threading.Lock()


def _page(tenant, site):
    with _lock:
        start = max(time.monotonic(), _next.get(tenant, 0))
        _next[tenant] = start + CRAWL_DELAY
    time.sleep(max(0, start - time.monotonic()))
    return net.get(f"https://{tenant}.csod.com/ux/ats/careersite/{site}/home", params={"c": tenant}).text


def _search(page, site, culture):
    api = re.search(r"https://[a-z0-9-]+\.api\.csod\.com", page)
    token = re.search(r'"token"\s*:\s*"([^"]+)"', page)
    if not api or not token:  # closed, or down for maintenance: the page is the same
        raise RuntimeError("no job search on the career site")
    rows, number = {}, 1
    while True:
        data = net.post(f"{api[0]}/rec-job-search/external/jobs", json={
            "careerSiteId": site, "careerSitePageId": site, "pageNumber": number, "pageSize": PAGE,
            "cultureId": culture[0], "cultureName": culture[1]},
            headers={"Authorization": "Bearer " + token[1]}).json()["data"]
        found = data.get("requisitions") or []
        rows.update((row["requisitionId"], row) for row in found)
        if not found or number * PAGE >= data["totalCount"]:
            return rows, data["totalCount"]
        number += 1


def _title(row):
    """Empty, or the form's own "<<ENTER DISPLAY JOB TITLE>>", when not written in this language."""
    title = boards.plain((row.get("displayJobTitle") or "").replace("&lt;", "<")) if row else ""
    return "" if title.lower() == "null" or "<<" in (row.get("displayJobTitle") or "").replace("&lt;", "<") else title


def _dates(rows, culture):
    """{id: ISO date}: 05/11 is read as the other dates of the site show, else as its language writes it."""
    found = {i: DATE.fullmatch(row.get("postingEffectiveDate") or "") for i, row in rows.items()}
    found = {i: [int(n) for n in m.groups()] for i, m in found.items() if m}
    day_first = any(a > 12 for a, _, c in found.values() if c > 31)
    month_first = any(b > 12 for _, b, c in found.values() if c > 31)
    if day_first == month_first:
        day_first = culture != "en-US"
    out = {}
    for i, (a, b, c) in found.items():
        year, month, day = (a, b, c) if a > 31 else (c, b, a) if day_first else (c, a, b)
        try:
            out[i] = datetime.date(year, month, day).isoformat()
        except ValueError:
            pass
    return out


def fetch_jobs(tenant_info, offset=0):
    tenant, site = tenant_info["token"]
    try:
        page = _page(tenant, site)
        number = re.search(r'"cultureID"\s*:\s*"?(\d+)', page)
        name = re.search(r'"cultureName"\s*:\s*"([^"]+)"', page)
        culture = (int(number[1]), name[1]) if number and name else (1, "en-US")
        rows, total = _search(page, int(site), culture)
        dates = _dates(rows, culture[1])
        if culture[1] != "en-US" and not all(map(_title, rows.values())):
            english, _ = _search(page, int(site), (1, "en-US"))
            rows = {i: row if _title(row) else english.get(i, row) for i, row in rows.items()}
        jobs = []
        for i, row in rows.items():
            title = _title(row)
            if not title:
                continue
            places = [{k: p[k] for k in ("country", "state", "city") if p.get(k)} for p in row.get("locations") or []]
            job = boards.make_job(
                tenant_info["label"], title,
                f"https://{tenant}.csod.com/ux/ats/careersite/{site}/home/requisition/{i}?c={tenant}",
                dates.get(i), "; ".join(p.get("city") or "" for p in places),
                text=boards.plain(row.get("externalDescription")))
            if any(places):
                job["locations"] = [p for p in places if p]
            jobs.append(job)
        return boards.result(jobs, total)
    except Exception as e:
        return boards.failed(e)
