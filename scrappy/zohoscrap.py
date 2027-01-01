import html
import json
import re

from . import boards, named

NAME = "ZOHO RECRUIT"
TENANTS_FILE = "data/zohorecruit.json"  # "host/portal|Company"
TIME_LIMIT = 3 * 60 * 60
load_tenants = boards.load_named
INPUT = re.compile(r"""<input\b(?:[^>"']|"[^"]*"|'[^']*')*>""")  # Zoho leaves > unescaped in values
PARSED = re.compile(r"JSON\.parse\('((?:[^'\\]|\\.)*)'\)")
ESCAPE = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", re.S)


def _hidden(page, name):
    for tag in INPUT.findall(page):
        if f'id="{name}"' in tag:
            value = re.search(r'\bvalue="([^"]*)"', tag)
            return json.loads(html.unescape(value.group(1))) if value else None


def fetch_jobs(tenant_info, offset=0):
    host, portal = tenant_info["token"].split("/", 1)
    try:
        page = boards.get(f"https://{host}/jobs/{portal}").text  # every job of the portal (750 at most)
        rows = _hidden(page, "jobs")
        if not isinstance(rows, list):
            if "Page does not exist" in page or "cl-error-block" in page:
                raise boards.Gone("no such career site")
            raise RuntimeError("no list of jobs on the page")
        jobs = []
        for j in rows:
            title = (j.get("Posting_Title") or j.get("Job_Opening_Name") or "").strip()
            if not title or j.get("Publish") is False:
                continue
            job = boards.make_job(tenant_info["label"], title, f"https://{host}/jobs/{portal}/{j['id']}",
                                  j.get("Date_Opened"), "", "remote" if j.get("Remote_Job") is True else None,
                                  boards.plain(j.get("Job_Description")))
            named.set_places(job, [(j.get("City"), j.get("State"), j.get("Country"))])
            jobs.append(job)
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return named.failed(e, offset)


def _unescape(match):
    code = match.group(1)
    return chr(int(code[1:], 16)) if len(code) > 1 else {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}.get(code, code)


def _description(job):
    for literal in PARSED.findall(boards.get(job["url"]).text):
        if "Posting_Title" in literal:
            data = json.loads(ESCAPE.sub(_unescape, literal))[0]
            if job.get("date") is None:
                job["date"] = boards.days_since(data.get("Date_Opened"))
            return boards.plain(data.get("Job_Description"))
    raise ValueError("no job details on the page")


def add_descriptions(jobs, deadline):
    # a list that has the text has the date too
    boards.add_descriptions([j for j in jobs if j.get("date") is None and not j.get("keywords")],
                            deadline, _description, NAME)
