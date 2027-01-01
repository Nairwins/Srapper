import html
import json
import re

from . import boards, named

NAME = "TALENTIO"
TENANTS_FILE = "data/talentio.json"  # "namespace/home id|Company"
TIME_LIMIT = 3 * 60 * 60
load_tenants = boards.load_named
PROPS = re.compile(r'<[^>]*data-react-class="[^"]*RecruitmentOpenPage(?:Home)?View"[^>]*>')


def _props(page):
    found = PROPS.search(page)
    if not found:
        raise RuntimeError("no job data on the page")
    return json.loads(html.unescape(re.search(r'data-react-props="([^"]*)"', found.group(0)).group(1)))


def fetch_jobs(tenant_info, offset=0):
    namespace, home = tenant_info["token"].split("/")
    try:
        data = _props(boards.get(f"https://open.talentio.com/r/1/c/{namespace}/homes/{home}").text)
        jobs = {}
        for group in data["recruitmentOpenPageHome"]["recruitmentPageGroups"]:
            for page in group["recruitmentOpenPages"]:
                url = page["publishedUrl"].split("?")[0]
                jobs.setdefault(url, boards.make_job(tenant_info["label"], page["name"].strip(), url))
        return boards.result(list(jobs.values()), len(jobs))
    except Exception as e:
        return named.failed(e, offset)


def _description(job):
    page = boards.get(job["url"]).text
    if named.posting(page):
        return named.fill(job, named.posting(page))
    data = _props(page)["recruitmentOpenPage"]  # a page without the JobPosting block
    return " ".join(f"{f.get('name')} {f.get('value')}" for k in ("requisitionDetails", "jobDescriptionDetails")
                    for f in data.get(k) or [] if f.get("selected") is not False)


def add_descriptions(jobs, deadline):  # the list has no place and no date
    boards.add_descriptions(jobs, deadline, _description, NAME)
