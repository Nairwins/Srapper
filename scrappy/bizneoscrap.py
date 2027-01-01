import re
from urllib.parse import urljoin

from . import boards, named

NAME = "BIZNEO"
TENANTS_FILE = "data/bizneo.json"  # "host|Company"
TIME_LIMIT = 3 * 60 * 60
load_tenants = boards.load_named
MODES = {"presencial": "onsite", "in situ": "onsite", "présentiel": "onsite", "in loco": "onsite", "on-site": "onsite", "on site": "onsite", "remoto": "remote", "remote": "remote",
         "teletrabajo": "remote", "a distancia": "remote", "à distance": "remote", "híbrido": "hybrid", "hibrido": "hybrid", "hybrid": "hybrid"}


def fetch_jobs(tenant_info, offset=0):
    site, page = f"https://{tenant_info['token']}/jobs", offset or 1
    try:
        if not offset:
            boards.check_robots(tenant_info["token"])
        text = boards.get(site, **({"page": page} if page > 1 else {})).text
        if 'id="job-board"' not in text:
            raise RuntimeError("not a job list")
        board, jobs = text.split('id="job-board"', 1)[1], []
        for card in re.split(r'<a\b(?=[^>]*class="[^"]*job-card)', board)[1:]:
            link = re.search(r'href="([^"?#]+/jobs/[^"?#/]+)', card)
            title = re.search(r'class="title"[^>]*>(.*?)</div>', card, re.S)
            details = re.search(r'class="details"[^>]*>(.*?)</div>', card, re.S)
            if not link or not title:
                continue
            spans = [boards.plain(s) for s in re.findall(r"<span>(.*?)</span>", details.group(1) if details else "", re.S)]
            job = boards.make_job(tenant_info["label"], boards.plain(title.group(1)), urljoin(site, link.group(1)),
                                  stated=next((MODES[s.lower()] for s in spans if s.lower() in MODES), None))
            named.set_places(job, [(s, None, None) for s in spans if s.lower() not in MODES])
            jobs.append(job)
        last = max([int(n) for n in re.findall(r"/jobs\?(?:[^\"]*&(?:amp;)?)?page=(\d+)", board)] + [1])
        done = not jobs or page >= last
        return boards.result(jobs, None, done, None if done else page + 1)
    except Exception as e:
        return named.failed(e, offset)


def _description(job):
    return boards.plain(" ".join(re.findall(r'general-content[^>]*>(.*?)</div>', boards.get(job["url"]).text, re.S)))


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME)
