"""Gives every scraper group of scrape.yml its chunks: a group that failed today gets the
chunks of its last good run (kept 7 days as artifacts). Stops the commit if too many failed.

    python3 tools/fill_groups.py parts
"""
import json
import os
import re
import subprocess
import sys

MAX_FAILED = 0.5  # more than this share missing today: keep yesterday's data as it is


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def main(parts):
    repo = os.environ["GITHUB_REPOSITORY"]
    with open(".github/workflows/scrape.yml", encoding="utf-8") as f:
        groups = re.findall(r"\{ group: ([\w-]+),", f.read())
    missing = [g for g in groups if not os.path.isdir(os.path.join(parts, f"chunks-{g}"))]
    print(f"{len(groups)} groups, missing today: {missing or 'none'}")
    if len(missing) > MAX_FAILED * len(groups):
        raise SystemExit("Too many groups failed, the published data is not replaced.")
    for group in missing:
        name = f"chunks-{group}"
        found = json.loads(gh("api", f"repos/{repo}/actions/artifacts?name={name}&per_page=50"))["artifacts"]
        found = [a for a in found if not a["expired"] and a["workflow_run"]["head_branch"] == "main"]
        if not found:
            print(f"  {group}: no earlier run to use")
            continue
        last = max(found, key=lambda a: a["created_at"])
        gh("run", "download", str(last["workflow_run"]["id"]), "-R", repo, "-n", name, "-D", os.path.join(parts, name))
        print(f"  {group}: using the run of {last['created_at']}")


if __name__ == "__main__":
    main(sys.argv[1])
