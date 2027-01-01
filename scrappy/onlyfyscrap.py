import re

from . import boards, named, net

NAME = "ONLYFY"
TENANTS_FILE = "data/onlyfy.json"  # "subdomain|Company"
TIME_LIMIT = 4 * 60 * 60
WORKERS = 4
net.RATE["onlyfy.jobs"] = 1  # robots.txt: Crawl-delay: 1
load_tenants = boards.load_named


def day_or_kind(fact):
    return re.search(r"\d\.\d{4}$|(?:full|part).?time|vollzeit|teilzeit|befristet|permanent|temporary|employee|freelance|"
                     r"praktik|intern(?:ship)?\b|werkstudent|working student|ausbildung|apprentice|marginal|geringf|trainee", fact, re.I)


def fetch_jobs(tenant_info, offset=0):
    site, page = f"https://{tenant_info['token']}.onlyfy.jobs", offset or 1
    try:
        text = boards.get(site + "/en", **({"page": page} if page > 1 else {})).text  # or the site's own language
        if "jobs-results-announcement" not in text:
            raise RuntimeError("not a job list")
        jobs = []
        for card in re.split(r'<a\b(?=[^>]*data-testid="job-card")', text)[1:]:
            link = re.search(r'href="(/[^"?]+/job/[A-Za-z0-9]+)', card)
            title = re.search(r'data-testid="job-title"[^>]*>(.*?)</h\d>', card, re.S)
            info = re.search(r'data-testid="job-more-info"[^>]*>(.*?)</div>', card, re.S)
            if not link or not title:
                continue
            facts = [f.strip() for f in boards.plain(info.group(1)).split("|")] if info else []
            day = next((m for f in facts for m in [re.fullmatch(r"(\d+)\.(\d+)\.(\d{4})", f)] if m), None)
            job = boards.make_job(tenant_info["label"], boards.plain(title.group(1)), site + link.group(1),
                                  f"{day[3]}-{int(day[2]):02}-{int(day[1]):02}" if day else None)
            if facts and facts[0] and not day_or_kind(facts[0]):
                named.set_places(job, [(facts[0], None, None)])
            jobs.append(job)
        count = re.search(r'data-testid="pagination-items-count"[^>]*>(.*?)</span>', text, re.S)  # "1-15 out of 38 jobs"
        numbers = re.findall(r"\d+", boards.plain(count.group(1))) if count else []
        done = not jobs or len(numbers) < 3 or int(numbers[1]) >= int(numbers[2])
        total = int(numbers[2]) if len(numbers) > 2 else len(jobs)
        return boards.result(jobs, total, done, None if done else page + 1)
    except Exception as e:
        return named.failed(e, offset)


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, named.from_posting, NAME, workers=4)
