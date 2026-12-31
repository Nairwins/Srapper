"""NEOGOV (governmentjobs.com): US cities, counties, states and schools. One RSS feed per agency."""
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from . import boards
from location_identity import normalize
from .codes.geoiso import CANADA, US, places

NAME = "NEOGOV"
TENANTS_FILE = "data/neogov.json"
load_tenants = boards.load_named
NS = "{http://www.neogov.com/namespaces/JobListing}"
STATE = re.compile(r",\s*([A-Z]{2})$")
TEXTS = ("description", NS + "examplesofduties", NS + "qualifications", NS + "supplementalinformation")


def _date(text):
    try:
        return parsedate_to_datetime(re.sub(r"(:\d\d:\d\d):\d+$", r"\1", (text or "").strip())).isoformat()
    except (TypeError, ValueError):
        return None


def _city(place, agency):
    """The place is often a building: "Civic Center - Davis, CA", "Water Department"."""
    parts = re.split(r",| [-–] ", re.sub(r"\b\d{5}(?:-\d{4})?\b", "", STATE.sub("", place)))
    town = re.match(r"(?:City|Town|Village) of ([^,(]+)", agency)
    for name in [p.strip() for p in reversed(parts)] + ([town.group(1).strip()] if town else []):
        if "US" in places()[0].get(normalize(name), {}):
            return name


def fetch_jobs(tenant_info, offset=0):
    agency = tenant_info["token"]
    try:
        answer = boards.get("https://www.governmentjobs.com/SearchEngine/JobsFeed", agency=agency)
        root = ET.fromstring(answer.content)
        if root.tag == "Error":  # "Invalid agency or RSS feed not enabled"
            raise boards.Gone(root.text)
        channel = root.find("channel")
        home = STATE.search(channel.findtext("title") or tenant_info["label"])
        jobs = []
        for item in channel.findall("item"):
            place = boards.plain(item.findtext(NS + "location"))
            state = STATE.search(place) or home
            state = state.group(1) if state else None
            job = boards.make_job(tenant_info["label"], boards.plain(item.findtext("title")),
                                  (item.findtext("link") or item.findtext("guid")).strip(),
                                  _date(item.findtext("pubDate")) or _date(item.findtext(NS + "advertiseFromDateUTC")),
                                  place, text=" ".join(boards.plain(item.findtext(t)) for t in TEXTS))
            country = "US" if state in US else "CA" if state in CANADA else state
            if country:
                city = _city(place, tenant_info["label"])
                job["locations"] = [{"country": country, **({"city": city} if city else {})}]
            jobs.append(job)
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed_strict(e)
