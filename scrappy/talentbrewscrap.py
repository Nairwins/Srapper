"""Radancy (TalentBrew) careers sites: the sitemap names every job page, and each page
carries a JobPosting block. (/search-jobs/ is closed by robots.txt, it is not used.)"""
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor

import requests

from . import boards
from .codes.date import days_since

NAME = "TALENTBREW"
TENANTS_FILE = "data/talentbrew.json"  # "host|company"
TIME_LIMIT = 4 * 60 * 60
WORKERS = 30
PAGES = 40  # job pages per call
ENTRY = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>(?:\s*<lastmod>\s*([^<\s]+))?")
# /job/city/title/company id/job id; a category page ends with three numbers
JOB = re.compile(r"(?:/(?!\d+/)[^/]+){3}/\d+/\d+/?$")
META = re.compile(r'<meta name="(job-tbcn-job-title|gtm_tbcn_location)" content="([^"]*)"')


def load_tenants(path):
    with open(path, "r", encoding="utf-8") as f:
        rows = [s.split("|") for s in json.load(f)]
    return [{"key": host, "label": name, "token": host} for host, name in rows]


def _urls(host):
    """job page addresses, last changed first"""
    found = dict(ENTRY.findall(boards.get(f"https://{host}/sitemap.xml").text))
    if not found:
        raise ValueError("no sitemap")
    found = {html.unescape(url): changed for url, changed in found.items() if JOB.search(url)}
    return sorted(found, key=lambda url: found[url], reverse=True)


def _posting(page):
    for block in boards.LD_JSON.findall(page):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return data
    meta = dict(META.findall(page))  # a few sites have no block
    text = page.partition("ats-description")[2].partition("<script")[0]
    return {"title": meta.get("job-tbcn-job-title"), "description": text,
            "place": (meta.get("gtm_tbcn_location") or "").replace("~", ", ")}


def _job(company, url):
    """The job, or None if its page is gone"""
    try:
        data = _posting(boards.get(url).text)
    except requests.HTTPError as e:
        if e.response.status_code in (404, 410):
            return None
        raise
    if not data.get("title"):
        return None
    places = data.get("jobLocation") or []
    places = [p.get("address") or {} for p in (places if isinstance(places, list) else [places]) if isinstance(p, dict)]
    found = []
    for a in places:
        entry = {"city": a.get("addressLocality"), "state": a.get("addressRegion"), "country": a.get("addressCountry")}
        entry = {k: v.strip() for k, v in entry.items() if isinstance(v, str) and v.strip()}
        if entry and entry not in found:
            found.append(entry)
    text = html.unescape(data["place"]) if "place" in data else boards.join(*(found[0].values() if found else ()))
    posted = re.sub(r"-(\d)(?!\d)", r"-0\1", str(data.get("datePosted") or ""))[:10]  # 2026-9-1
    remote = "remote" if data.get("jobLocationType") == "TELECOMMUTE" else None
    job = boards.make_job(company, html.unescape(data["title"]).strip(), url, None, text, remote,
                          html.unescape(data.get("description") or ""))
    job["date"] = days_since(posted)
    if found:
        job["locations"] = found
    return job


def fetch_jobs(tenant_info, offset=0):
    try:
        if "urls" not in tenant_info:
            tenant_info["urls"] = _urls(tenant_info["token"])
        urls = tenant_info["urls"]
        with ThreadPoolExecutor(4) as pool:
            jobs = [j for j in pool.map(lambda u: _job(tenant_info["label"], u), urls[offset:offset + PAGES]) if j]
        offset += PAGES
        done = offset >= len(urls)
        return boards.result(jobs, len(urls), done, None if done else offset)
    except Exception as e:
        return boards.failed(e)
