"""One polite HTTP client for every scraper.

Requests are paced per site (all of *.breezy.hr is one site, each Workday cluster is one).
A 429/503 pauses the whole site, using Retry-After when it is sent. A site that keeps
refusing is left alone instead of hammered.
"""
import collections
import threading
import time
from urllib.parse import urlparse

import requests

USER_AGENT = "Srapper/1.0 (+https://github.com/Nairwins/Srapper)"
DEFAULT_RATE = 8  # requests per second for one site
RATE = {"workable.com": 0.8,  # 500 requests in ten minutes, then refusals until those ten minutes are over
        "personio.de": 1.5,   # refuses after a few minutes at 3 a second
        "recruitee.com": 3, "paylocity.com": 4, "bamboohr.com": 20,
        "lever.co": 1,  # the Crawl-delay in its robots.txt
        # Workday: these clusters take one request a second, the others (Cloudflare) one in twelve
        **{f"{wd}.myworkdayjobs.com": 1 for wd in ("wd10", "wd12", "wd102", "wd105", "wd107", "wd108")},
        "myworkdayjobs.com": 1 / 12}
TRIES = 3
MAX_PAUSE = 120
GIVE_UP_AFTER = 8       # refusals in a row before a site is left alone
REST = 5 * 60           # ... for this long, then one more try
CHALLENGES = 5          # bot challenges in a row end the site for the whole run

COUNTS = collections.Counter()  # (site, status) -> answers, printed at the end of a run
_local = threading.local()
_lock = threading.Lock()
_sites = {}


class Blocked(Exception):
    """The site refuses us: not a sign that the company is gone."""


class _Site:
    def __init__(self, rate):
        self.gap = 1 / rate
        self.next = 0.0
        self.pause = 5
        self.refused_at = 0.0
        self.refused = self.challenged = 0
        self.closed_until = 0.0
        self.lock = threading.Lock()


def site_name(url):
    labels = (urlparse(url).hostname or "").split(".")
    if labels[-2:] == ["myworkdayjobs", "com"]:
        return ".".join(labels[-3:])
    if labels[-2:] == ["oraclecloud", "com"]:  # every company has its own server
        return ".".join(labels)
    size = 3 if len(labels) > 2 and labels[-2] in ("co", "com", "org", "net", "gov", "ac") else 2
    return ".".join(labels[-size:])


def rate(url):
    """Requests per second allowed for a URL or site name; the first matching line of RATE wins."""
    name = site_name(url) if "//" in url else url
    return next((r for end, r in RATE.items() if name == end or name.endswith("." + end)), DEFAULT_RATE)


def _site(name):
    with _lock:
        if name not in _sites:
            _sites[name] = _Site(rate(name))
        return _sites[name]


def _wait(site, name):
    with site.lock:
        now = time.monotonic()
        if site.closed_until > now:
            raise Blocked(f"{name} refuses us, left alone")
        start = max(now, site.next)
        site.next = start + site.gap
    time.sleep(max(0, start - now))


def _refused(site, response, sent):
    challenge = response.headers.get("cf-mitigated") == "challenge"
    after = response.headers.get("Retry-After") or ""
    with site.lock:
        now = time.monotonic()
        if sent < site.refused_at:
            return  # sent before the last refusal: the same burst, already paused for
        site.refused_at = now
        site.refused += 1
        site.challenged = site.challenged + 1 if challenge else 0
        if site.challenged >= CHALLENGES:
            site.closed_until = float("inf")
        elif site.refused >= GIVE_UP_AFTER:
            site.closed_until = now + REST
            site.refused = GIVE_UP_AFTER - 1  # one more refusal closes it again
        else:
            pause = min(MAX_PAUSE, max(int(after) if after.isdigit() else 0, site.pause, 2 * site.gap))
            if site.next < now + pause:  # one pause for a burst of refusals, not one each
                site.next = now + pause
                site.pause = min(MAX_PAUSE, site.pause * 2)


def session():
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.headers["User-Agent"] = USER_AGENT
    return _local.session


def request(method, url, tries=TRIES, timeout=30, **kwargs):
    """Paced request with retries. Raises Blocked, requests.HTTPError (4xx) or RuntimeError."""
    name = site_name(url)
    site = _site(name)
    last = "no answer"
    for attempt in range(tries):
        _wait(site, name)
        sent = time.monotonic()
        try:
            r = session().request(method, url, timeout=timeout, **kwargs)
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError) as e:  # the last one: cut off half way
            last = type(e).__name__
            COUNTS[name, last] += 1
            time.sleep(2 * (attempt + 1))
            continue
        COUNTS[name, r.status_code] += 1
        if r.status_code in (429, 503):
            _refused(site, r, sent)
            last = f"HTTP {r.status_code}"
            continue
        with site.lock:
            site.refused = site.challenged = 0
            site.pause = 5
        if r.status_code >= 500:
            last = f"HTTP {r.status_code}"
            time.sleep(2 * (attempt + 1))
            continue
        r.raise_for_status()
        return r
    if last.startswith("HTTP 4") or last == "HTTP 503":
        raise Blocked(f"{name}: {last}")
    raise RuntimeError(f"{last} after {tries} tries")


def get(url, **kwargs):
    return request("GET", url, **kwargs)


def post(url, **kwargs):
    return request("POST", url, **kwargs)


def report():
    sites = collections.defaultdict(dict)
    for (name, status), n in COUNTS.items():
        sites[name][status] = n
    for name, statuses in sorted(sites.items(), key=lambda s: -sum(s[1].values()))[:25]:
        print(f"  {name}: " + ", ".join(f"{s}: {n:,}" for s, n in sorted(statuses.items(), key=lambda x: -x[1])))
