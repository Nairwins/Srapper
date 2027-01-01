"""Shared by the scrapers whose companies live on their own hosts (Oracle, SuccessFactors, Taleo)."""
import json
import re
import threading
from urllib.parse import urlsplit

import requests

from . import boards, net

_lock = threading.Lock()
_rules = {}
_owners = {}


def load(path):
    """"host|company" or "host|site|company" entries."""
    tenants = []
    with open(path, "r", encoding="utf-8") as f:
        for entry in json.load(f):
            host, *site, name = entry.split("|")
            tenants.append({"key": entry, "label": boards.file_name(name) or host, "wd": host, "site": site[0] if site else ""})
    return tenants


def mine(tenant_info, *job_id):
    """A company often has several sites listing the same job: the first site read keeps it."""
    with _lock:
        return _owners.setdefault(job_id, tenant_info["key"]) == tenant_info["key"]


def _parse(text):
    """The robots.txt rules for us, else those for everyone: [(allow, path)]"""
    groups, agents, open_group = {}, [], False
    for line in text.splitlines():
        field, _, value = line.split("#")[0].partition(":")
        field, value = field.strip().lower(), value.strip()
        if field == "user-agent":
            agents = agents + [value.lower()] if open_group else [value.lower()]
            open_group = True
            groups.setdefault(value.lower(), [])
        elif field in ("allow", "disallow"):
            open_group = False
            for agent in agents if value else []:
                groups[agent].append((field == "allow", value))
    return groups.get("srapper", groups.get("*", []))


def _matches(rule, path):
    pattern = re.escape(rule).replace(r"\*", ".*")
    return re.match(pattern[:-2] + "$" if pattern.endswith(r"\$") else pattern, path)


def check_robots(url):
    """Raise net.Blocked when the host's robots.txt closes this url (the longest rule wins)."""
    parts = urlsplit(url)
    if parts.netloc not in _rules:
        try:
            _rules[parts.netloc] = _parse(net.get(f"https://{parts.netloc}/robots.txt").text)
        except requests.HTTPError:  # 4xx: there are no rules
            _rules[parts.netloc] = []
    path = parts.path + ("?" + parts.query if parts.query else "")
    hits = [(len(rule), allow) for allow, rule in _rules[parts.netloc] if _matches(rule, path)]
    if hits and not max(hits)[1]:
        raise net.Blocked("closed by robots.txt")


def read_json(response):
    """A maintenance or error page with status 200 is not a sign that the company is gone."""
    try:
        return response.json()
    except ValueError:
        raise net.Blocked("no JSON in the answer") from None
