import re

from . import boards, named

NAME = "HERP"
TENANTS_FILE = "data/herp.json"  # "slug|Company"
TIME_LIMIT = 3 * 60 * 60
load_tenants = boards.load_named


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        page = boards.get(f"https://herp.careers/v1/{token}").text
        if "requisition-list" not in page:
            raise RuntimeError("not a job list")
        jobs = {}
        for card in page.split("requisition-list-card__header-anchor")[1:]:
            link = re.search(rf'href="(/v1/{re.escape(token)}/[^"/?#]+)"', card)
            title = re.search(r"<h2[^>]*>(.*?)</h2>", card, re.S)
            if link and title:
                url = "https://herp.careers" + link.group(1)
                jobs.setdefault(url, boards.make_job(tenant_info["label"], boards.plain(title.group(1)), url))
        return boards.result(list(jobs.values()), len(jobs))
    except Exception as e:
        return named.failed(e, offset)


def add_descriptions(jobs, deadline):  # the list has no place and no date
    boards.add_descriptions(jobs, deadline, named.from_posting, NAME)
