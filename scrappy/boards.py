"""Shared helpers for the one-request-per-board scrapers."""
import html
import collections
import json
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import net, reuse
from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations


def load_slugs(path):
    """A JSON list of board slugs."""
    with open(path, "r", encoding="utf-8") as f:
        return [{"key": s, "label": s, "token": s} for s in json.load(f)]


def file_name(name):
    """A company name that is safe in a file name, and has no comma: the API's company filter splits there."""
    return " ".join(re.sub(r'[/\\:*?"<>|\x00-\x1f]+', "-", name.replace(",", " ")).split())[:80]


def load_named(path):
    """A JSON list of "slug" or "slug|Company name": the slug addresses the board, the name is shown."""
    tenants = []
    with open(path, "r", encoding="utf-8") as f:
        for entry in json.load(f):
            slug, _, name = entry.partition("|")
            tenants.append({"key": entry, "label": file_name(name) or slug, "token": slug, "site": slug})
    return tenants


def load_ids(path):
    """A JSON list of "id|...|Company name": token holds the ids."""
    tenants = []
    with open(path, "r", encoding="utf-8") as f:
        for entry in json.load(f):
            *ids, name = entry.split("|")
            tenants.append({"key": entry, "label": file_name(name) or ids[0], "token": ids, "site": "_".join(ids)})
    return tenants


def check_robots(host):
    """Raise when this host's robots.txt closes it to everyone, or to search services.
    For platforms where each company sets its own robots.txt."""
    try:
        lines = net.get(f"https://{host}/robots.txt").text.splitlines()
    except requests.HTTPError:
        return  # no robots.txt, nothing is forbidden
    everyone = naming = False
    for line in lines:
        name, _, value = (part.strip().lower() for part in line.partition("#")[0].partition(":"))
        if name == "user-agent":
            everyone = value == "*" or (naming and everyone)
        elif everyone and ((name == "disallow" and value == "/")
                           or (name == "content-signal" and "search=no" in value.replace(" ", ""))):
            raise net.Blocked("robots.txt does not want us")
        if name:
            naming = name == "user-agent"


def get(url, **params):
    """Paced GET (see net.py); keywords are query parameters."""
    return net.get(url, params=params or None)


def make_job(company, title, url, posted=None, location="", stated=None, text=""):
    job = {
        "company": company,
        "title": title,
        "url": url,
        "date": days_since(posted),
        "seniority": extract_experience_level(title),
        "remote": is_remote(location, title),
    }
    set_remote_type(job, stated, location, title)
    locations = extract_locations([location]) if location else []
    if locations:
        job["locations"] = locations
    keywords = extract_keywords(f"{title} {text}")  # the text itself is not saved
    if keywords:
        job["keywords"] = keywords
    return job


def join(*parts):
    return ", ".join(p for p in parts if p)


class Gone(Exception):
    """The site itself says this board does not exist."""


def result(jobs, total=None, done=True, next_offset=None):
    return {"jobs": jobs, "total": total, "error": None, "done": done, "next_offset": next_offset}


def failed(error):
    """error_type "not_found" is what the health check removes: a 404 or 410, or an answer
    that is not a job board. Blocking and network trouble are kept."""
    gone = isinstance(error, (ValueError, KeyError, TypeError, AttributeError, SyntaxError))
    if isinstance(error, requests.HTTPError):
        gone = error.response is not None and error.response.status_code in (404, 410)
    return {"jobs": [], "total": None, "error": str(error), "done": True, "next_offset": None,
            "error_type": "not_found" if gone else "other"}


def failed_strict(error):
    """failed(), but only a 404, 410 or Gone counts as "not_found": a page we cannot read may be
    a block or a changed site, and must not empty the company list."""
    out = failed(error)
    if not isinstance(error, requests.HTTPError):
        out["error_type"] = "not_found" if isinstance(error, Gone) else "other"
    return out


# ------------------------------------------------------------
# descriptions: one request per job, after every job is listed
# ------------------------------------------------------------

LD_JSON = re.compile(r'<script[^>]*application/ld(?:\+|&#x2B;|&#43;)json[^>]*>(.*?)</script>', re.S)


def page_description(url):
    """The description in a job page's JobPosting block."""
    for block in LD_JSON.findall(get(url).text):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return data.get("description") or ""
    raise ValueError("no description on the page")


def add_descriptions(jobs, deadline, fetch_text, name, workers=20):
    """Add keywords from fetch_text(job), newest first, until the deadline. Jobs known from the
    last update are not read again, and equal jobs are read once (reuse.py).
    Stops too when 200 jobs in a row fail (blocked, or the site changed)."""
    def age(job):
        date = job.get("date")
        return date if isinstance(date, int) else 9_999 if date else 10_000  # "30+", then unknown

    def one(job):
        try:
            text = fetch_text(job)
        except Exception as e:
            why[re.sub(r"https?://\S+|\d{4,}", "*", f"{type(e).__name__} {e}")[:80]] += 1
            return False
        keywords = extract_keywords(f"{job.get('title') or ''} {text}")  # the text itself is not saved
        if keywords:
            job["keywords"] = keywords
        return True

    why = collections.Counter()
    # companies are mixed: one with hundreds of unreadable pages in a row must not look like a block
    jobs, copies = reuse.known(jobs, name)
    ordered = sorted(random.sample(jobs, len(jobs)), key=age)
    done = read = failures = 0
    with ThreadPoolExecutor(workers) as pool:
        while done < len(ordered) and time.monotonic() < deadline and failures < 200:
            batch = ordered[done:done + workers]
            for ok in pool.map(one, batch):
                read += ok
                failures = 0 if ok else failures + 1
            done += len(batch)
            if done % 1000 < workers:
                print(f"{name} descriptions: {done:,}/{len(ordered):,}")
    reuse.share(ordered, copies)
    print(f"{name}: read {read:,} descriptions for {len(ordered):,} jobs"
          + (f", not read: {dict(why.most_common(3))}" if why else ""))


# ------------------------------------------------------------
# job pages: the JobPosting block also carries the date
# ------------------------------------------------------------

def page_posting(url):
    """A job page's JobPosting block."""
    for block in LD_JSON.findall(get(url).text):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return data
    raise ValueError("no job details on the page")


def posting_text(job):
    """Description of a job, and its date and locations if the listing did not give them."""
    data = page_posting(job["url"])
    if job.get("date") is None and data.get("datePosted"):
        job["date"] = days_since(data["datePosted"])
    if not job.get("locations"):
        places = data.get("jobLocation") or []
        for place in places if isinstance(places, list) else [places]:
            address = place.get("address") if isinstance(place, dict) else None
            country = address.get("addressCountry") if isinstance(address, dict) else None
            country = country.get("name") if isinstance(country, dict) else country
            if country:
                entry = {"country": country}
                if address.get("addressLocality"):
                    entry["city"] = address["addressLocality"]
                if entry not in job.setdefault("locations", []):
                    job["locations"].append(entry)
    return html.unescape(data.get("description") or "")


def plain(fragment):
    """An HTML fragment as one line of text."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())
