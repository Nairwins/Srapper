"""SAP SuccessFactors career sites: "host|company".
One feed holds every job with its text, but no dates: those come from the search pages, where a site shows them."""
import random
import re
import tempfile
from datetime import datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests

from location_identity import country_id

from . import boards, net, reuse, sites
from .codes.date import days_since
from .codes.geoiso import US

NAME = "SUCCESSFACTORS"
TENANTS_FILE = "data/successfactors.json"
load_tenants = sites.load
WORKERS = 16
TIME_LIMIT = 3 * 60 * 60  # listing and missing dates together
POSTED = re.compile(r'itemprop="datePosted" content="\w{3} (\w{3} \d{2}) [\d:]+ \S+ (\d{4})"')
PLACE = re.compile(r"^(.+?)\s*\(((?:[^()]|\([^()]*\))*(?:,(?:[^()]|\([^()]*\))*|\b[A-Z]{2}))\)\s*$", re.S)  # "Title (City, ST, US, 12345)"
DATE = re.compile(r'class="jobDate[^>]*>\s*([^<]*\d{4})\s*<')
G = "{http://base.google.com/ns/1.0}"


def _locations(place):
    """"City, State, Country code, Postcode", with parts missing"""
    place = re.sub(r"^[A-Z]{2}-(?:[A-Z]{2}-)?(?=[A-Z][a-z])", "", place)  # "US-NY-Rochester, NY, US"
    parts = [p.strip() for p in place.split(",") if p.strip()]
    while len(parts) > 1 and re.search(r"\d", parts[-1]):
        parts.pop()
    if not parts or not re.fullmatch(r"[A-Z]{2}", parts[-1]) or not country_id(parts[-1]) or (len(parts) == 2 and parts[1] in US):
        return None  # "Atlanta, GA": left to the text parser
    country = {"UK": "GB"}.get(parts[-1], parts[-1])
    return [{"country": country, "city": parts[0]} if len(parts) > 1 else {"country": country}]


def _download(url, file):
    """Saved before it is read: the servers drop a slow reader. Feeds reach hundreds of MB."""
    for attempt in (1, 2, 3):
        file.seek(0)
        file.truncate()
        try:
            with net.get(url, stream=True, timeout=120) as r:
                for chunk in r.iter_content(1 << 16):
                    file.write(chunk)
                file.seek(0)
                return r.url
        except (requests.exceptions.ChunkedEncodingError, requests.ConnectionError):
            if attempt == 3:
                raise


def _dates(host):
    """{job number: date} from the search pages, newest first (many sites show no dates)"""
    url, dates, start = f"https://{host}/search/", {}, 0
    try:
        sites.check_robots(url)
        while True:
            page = net.get(url, params={"q": "", "sortColumn": "referencedate", "sortDirection": "desc",
                                        "startrow": start, "locale": "en_US"}).text
            new = {}
            for row in page.split("data-row")[1:]:
                job, date = re.search(r"/job/[^\"]*?/(\d+)/", row), DATE.search(row)
                for form in ("%b %d, %Y", "%d %b %Y", "%d.%m.%Y") if job and date else ():
                    try:
                        new[job[1]] = datetime.strptime(date[1].strip(), form).isoformat()
                    except ValueError:
                        pass
            if not new.keys() - dates.keys():
                return dates
            dates.update(new)
            start += len(new)
    except Exception as e:  # dates are a bonus
        print(f"{NAME} {host}: {len(dates)} dates, then {str(e)[:80]}")
        return dates


def _items(file):
    """One <item> at a time."""
    parser = ElementTree.XMLPullParser(["start", "end"])
    path = []
    while chunk := file.read(1 << 16):
        parser.feed(chunk)
        for event, element in parser.read_events():
            if event == "start":
                path.append(element)
                continue
            path.pop()
            if element.tag == "item":
                yield element
                path[-1].remove(element)
    parser.close()


def fetch_jobs(tenant_info, offset=0):
    url = f"https://{tenant_info['wd']}/sitemal.xml"
    jobs, seen = [], set()
    try:
        sites.check_robots(url)
        with tempfile.TemporaryFile() as feed:
            landed = _download(url, feed)
            if not urlsplit(landed).path.lower().endswith("/sitemal.xml"):
                return {**boards.failed(f"now redirects to {landed}"), "error_type": "not_found"}
            for item in _items(feed):
                link, title = (item.findtext("link") or "").strip(), " ".join((item.findtext("title") or "").split())
                if not link or not title or link in seen:
                    continue
                seen.add(link)
                place = item.findtext(G + "location") or ""
                match = PLACE.match(title)
                if match and ("," in match[2] or match[2] == place):  # not "Nurse (RN)"
                    title, place = match[1], match[2] if match[2].count(",") >= place.count(",") else place
                job = boards.make_job(tenant_info["label"], title, link, None, place,
                                      text=boards.plain(item.findtext("description")))
                locations = _locations(place)
                if locations:
                    job["locations"] = locations
                jobs.append(job)
        dates = _dates(tenant_info["wd"]) if jobs else {}
        for job in jobs:
            number = re.search(r"/(\d+)/?(?:\?.*)?$", job["url"])
            job["date"] = days_since(dates.get(number[1])) if number else None
        return boards.result(jobs, len(jobs))
    except ElementTree.ParseError as e:  # a broken feed, or a page that is no feed: not a dead company
        if jobs:
            return boards.result(jobs, len(jobs))
        return {**boards.failed(e), "error": "no feed: " + str(e).split(":")[0], "error_type": "other"}
    except Exception as e:
        gone = getattr(getattr(e, "response", None), "status_code", None) == 410
        return {**boards.failed(e), **({"error_type": "not_found"} if gone else {})}


def _page_date(entry):
    found = POSTED.search(boards.get(entry["url"]).text)
    entry["job"]["date"] = days_since(datetime.strptime(" ".join(found.groups()), "%b %d %Y").isoformat())
    return ""


def add_descriptions(jobs, deadline):
    """The feed gave the descriptions: only the missing dates are read, one page per job."""
    reuse.known([j for j in jobs if j.get("date") is None], NAME)  # fills the dates of the last update
    missing = [{"url": j["url"], "job": j} for j in jobs if j.get("date") is None]
    random.shuffle(missing)  # mixes the sites, each has its own pace
    boards.add_descriptions(missing, deadline, _page_date, NAME)
