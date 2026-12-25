from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from . import boards

NAME = "TEAMTAILOR"
TENANTS_FILE = "data/teamtailor.json"
TT = "{https://teamtailor.com/locations}"
load_tenants = boards.load_slugs


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        r = boards.get(f"https://{token}.teamtailor.com/jobs.rss", per_page=100, offset=offset)
        items = ElementTree.fromstring(r.content).findall("channel/item")
        jobs = []
        for item in items:
            posted = item.findtext("pubDate")
            if posted:
                posted = parsedate_to_datetime(posted).isoformat()
            places = [boards.join(p.findtext(f"{TT}city"), p.findtext(f"{TT}country"))
                      for p in item.iter(f"{TT}location")]
            status = item.findtext("remoteStatus")
            jobs.append(boards.make_job(
                token, item.findtext("title") or "", item.findtext("link"), posted,
                "; ".join(filter(None, places)), {"fully": "remote", "hybrid": "hybrid"}.get(status),
                item.findtext("description") or ""))
        done = len(items) < 100
        return boards.result(jobs, None, done, None if done else offset + 100)
    except Exception as e:
        return boards.failed(e)
