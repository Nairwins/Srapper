import collections
import glob
import gzip
import json
import os
import re
import sys
import threading
import time
import traceback

from concurrent.futures import ThreadPoolExecutor, as_completed

from rich.console import Console
from rich.live import Live
from rich.table import Table

from scrappy import workdscrap
from scrappy import greenscrap
from scrappy import ashscrap
from scrappy import leverscrap
from scrappy import bambooscrap
from scrappy import workascrap
from scrappy import recruitscrap
from scrappy import personioscrap
from scrappy import googlescrap
from scrappy import applescrap
from scrappy import metascrap
from scrappy import amazonscrap
from scrappy import paylocityscrap
from scrappy import smartscrap
from scrappy import teamscrap
from scrappy import ripplingscrap
from scrappy import breezyscrap
from scrappy import pinpointscrap
from scrappy import jobvitescrap
from scrappy import jazzhrscrap
from scrappy import joinscrap
from scrappy import polymerscrap
from scrappy import hrmosscrap
from scrappy import ycombinatorscrap
from scrappy import indiesscrap
from scrappy import hireologyscrap
from scrappy import applicantproscrap
from scrappy import isolvedscrap
from scrappy import hiringthingscrap
from scrappy import careerplugscrap
from scrappy import neogovscrap
from scrappy import applitrackscrap
from scrappy import clearcompanyscrap
from scrappy import adpscrap
from scrappy import adpmyscrap
from scrappy import dayforcescrap
from scrappy import cornerstonescrap
from scrappy import recruiterboxscrap
from scrappy import comeetscrap
from scrappy import catsscrap
from scrappy import jobscorescrap
from scrappy import oraclescrap
from scrappy import successscrap
from scrappy import taleoscrap
from scrappy import zohoscrap
from scrappy import pandapescrap
from scrappy import gupyscrap
from scrappy import manatalscrap
from scrappy import softgardenscrap
from scrappy import beisenscrap
from scrappy import bitescrap
from scrappy import herpscrap
from scrappy import gemscrap
from scrappy import kekascrap
from scrappy import talentioscrap
from scrappy import onlyfyscrap
from scrappy import bizneoscrap
from scrappy import homerunscrap
from scrappy import feishuscrap
from scrappy import traffitscrap
from scrappy import factorialscrap
from scrappy import eightfoldscrap
from scrappy import phenomscrap
from scrappy import talentbrewscrap
from scrappy import avaturescrap
from scrappy import sitesscrap
from scrappy import giantscrap
from scrappy import net
from scrappy.codes.geoiso import iso_locations


# ============================================================
# CONFIG - change this to pick which scraper(s) run
# ============================================================

# One name, several separated by commas, or "all". Also: python scrap.py amazon,google
# The order here is the order they run in.
SCRAPERS = {
    "amazon": amazonscrap, "google": googlescrap, "apple": applescrap,
    "ashby": ashscrap, "greenhouse": greenscrap, "lever": leverscrap,
    "bamboohr": bambooscrap, "workable": workascrap, "recruitee": recruitscrap,
    "personio": personioscrap, "meta": metascrap,
    "paylocity": paylocityscrap,
    "smartrecruiters": smartscrap,
    "teamtailor": teamscrap,
    "rippling": ripplingscrap,
    "breezy": breezyscrap,
    "pinpoint": pinpointscrap,
    "jobvite": jobvitescrap, "jazzhr": jazzhrscrap, "join": joinscrap,
    "polymer": polymerscrap, "hrmos": hrmosscrap, "ycombinator": ycombinatorscrap,
    "workwithindies": indiesscrap,
    "workday": workdscrap,
    "hireology": hireologyscrap,
    "applicantpro": applicantproscrap,
    "isolved": isolvedscrap,
    "hiringthing": hiringthingscrap,
    "careerplug": careerplugscrap,
    "neogov": neogovscrap,
    "applitrack": applitrackscrap,
    "clearcompany": clearcompanyscrap,
    "adp": adpscrap,
    "adpmyjobs": adpmyscrap,
    "dayforce": dayforcescrap,
    "cornerstone": cornerstonescrap,
    "recruiterbox": recruiterboxscrap,
    "comeet": comeetscrap,
    "cats": catsscrap,
    "jobscore": jobscorescrap,
    "oracle": oraclescrap,
    "successfactors": successscrap,
    "taleo": taleoscrap,
    "zoho": zohoscrap,
    "pandape": pandapescrap,
    "gupy": gupyscrap,
    "manatal": manatalscrap,
    "softgarden": softgardenscrap,
    "beisen": beisenscrap,
    "bite": bitescrap,
    "herp": herpscrap,
    "gem": gemscrap,
    "keka": kekascrap,
    "talentio": talentioscrap,
    "onlyfy": onlyfyscrap,
    "bizneo": bizneoscrap,
    "homerun": homerunscrap,
    "feishu": feishuscrap,
    "traffit": traffitscrap,
    "factorial": factorialscrap,
    "eightfold": eightfoldscrap,
    "phenom": phenomscrap,
    "talentbrew": talentbrewscrap,
    "avature": avaturescrap,
    "sites": sitesscrap,
    "giants": giantscrap,
}
SCRAPER = "all"
SOURCE = "default"  # "default" = module's own tenants file, or path to a custom tenants JSON file

MAX_WORKERS = 20
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "output")

# Once this many jobs have accumulated across finished tenants,
# merge them into one gzip-compressed chunk.
CHUNK_JOB_CAP = 50_000
CHUNKING_ENABLED = True

# Be a decent citizen between pages/tenants.
REQUEST_DELAY = 0.2

# Safety net: no single tenant may page more than this.
MAX_PAGES = 1000
MAX_TENANT_SECONDS = 60 * 60  # keep what was collected and move on

# GitHub kills a job at 6h and nothing gets committed, so stop fetching before that.
RUN_DEADLINE = time.monotonic() + 5.5 * 60 * 60


# ============================================================
# TERMINAL STATUS (generic - works for any scraper module)
# ============================================================

console = Console()


class StatusDisplay:

    def __init__(self, total_tenants, title, job_limit=None):
        self.total_tenants = total_tenants
        self.title = title
        self.job_limit = job_limit
        self.lock = threading.Lock()

        # Only currently running workers are stored here.
        self.tenants = {}

        self.completed = 0
        self.failed = 0
        self.empty = 0
        self.total_jobs = 0

        self._live = Live(
            self._render(),
            console=console,
            refresh_per_second=4,
        )

    def start(self):
        self._live.start()

    def stop(self):
        with self.lock:
            table = self._render()

        self._live.update(table, refresh=True)
        self._live.stop()
        print()

    def update(self, key, label, collected=0, total=None, offset=0, state="RUNNING"):
        with self.lock:
            self.tenants[key] = {
                "label": label,
                "collected": collected,
                "total": total,
                "offset": offset,
                "state": state,
            }
            table = self._render()

        self._live.update(table)

    def finish(self, key, count, failed=False, empty=False):
        with self.lock:
            self.tenants.pop(key, None)
            self.completed += 1

            if failed:
                self.failed += 1

            if empty:
                self.empty += 1

            self.total_jobs += count
            table = self._render()

        self._live.update(table)

    def _render(self):
        table = Table(
            title=self.title,
            caption=(
                f"Workers: {MAX_WORKERS}    "
                f"Active: {len(self.tenants)}/{MAX_WORKERS}    "
                f"Completed: {self.completed}/{self.total_tenants}    "
                f"Failed: {self.failed}    "
                f"Empty: {self.empty}    "
                f"Jobs: {self.total_jobs}"
            ),
            expand=True,
        )

        table.add_column("Tenant", style="cyan", no_wrap=True, width=20)
        table.add_column("Progress", width=45)
        table.add_column("Offset", justify="right")

        items = list(self.tenants.values())

        for item in items:
            collected = item["collected"]
            total = item["total"]

            if total:
                display_total = min(total, self.job_limit) if self.job_limit else total
                percentage = min(100, int((collected / display_total) * 100))
                bar_width = 30
                filled = int(bar_width * percentage / 100)
                bar = "█" * filled + "░" * (bar_width - filled)
                progress = f"{bar} {collected:,}/{display_total:,}"
            else:
                progress = f"{'░' * 30} {collected:,}/?"

            table.add_row(item["label"], progress, str(item["offset"]))

        if not items:
            table.add_row("—", "no active workers", "—")

        return table


# ============================================================
# SAVE JSON
# ============================================================

def save_jobs(jobs, output_file):
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(jobs, f, indent=4, ensure_ascii=False)


def output_path(module, tenant_info, output_dir=OUTPUT_DIR):
    """Return a collision-free file path for one configured ATS site."""
    label = tenant_info["label"]
    wd = tenant_info.get("wd", "")
    site = tenant_info.get("site", "")
    safe_site = re.sub(r"[^A-Za-z0-9._-]+", "_", site)
    return os.path.join(output_dir, f"{module.NAME}_{label}_{wd}_{safe_site}_jobs.json")


# ============================================================
# CHUNKED MERGE + GZIP (generic - operates on *_jobs.json files
# regardless of which scraper produced them)
# ============================================================

def _next_chunk_index(output_dir=OUTPUT_DIR):
    existing_chunks = glob.glob(os.path.join(output_dir, "chunk_*.json.gz"))

    indexes = []
    for path in existing_chunks:
        match = re.search(r"chunk_(\d+)\.json\.gz$", os.path.basename(path))
        if match:
            indexes.append(int(match.group(1)))

    return max(indexes) + 1 if indexes else 1


def flush_chunk(files, chunk_index, output_dir=OUTPUT_DIR):
    if not files:
        return 0

    all_jobs = []
    readable_files = []
    bad_files = []

    for path in files:
        try:
            with open(path, "r", encoding="utf-8") as f:
                jobs = json.load(f)

            if isinstance(jobs, list):
                all_jobs.extend(jobs)
                readable_files.append(path)
            else:
                bad_files.append((path, "not a JSON list"))

        except (OSError, ValueError) as e:
            bad_files.append((path, str(e)))

    for job in all_jobs:  # locations -> ISO2 country codes (worldcities.csv)
        if isinstance(job, dict):
            iso_locations(job)

    if not all_jobs:
        for path in readable_files:
            try:
                os.remove(path)
            except OSError:
                pass
        return 0

    chunk_path = os.path.join(output_dir, f"chunk_{chunk_index:04d}.json.gz")

    with gzip.open(chunk_path, "wt", encoding="utf-8") as f:
        json.dump(all_jobs, f, ensure_ascii=False, separators=(",", ":"))

    raw_size = sum(os.path.getsize(path) for path in readable_files if os.path.exists(path))
    compressed_size = os.path.getsize(chunk_path)
    savings = (100 * (1 - compressed_size / raw_size)) if raw_size else 0

    print(
        f"[chunk {chunk_index}] {len(readable_files)} tenant file(s), "
        f"{len(all_jobs):,} jobs -> {chunk_path} "
        f"({raw_size:,} -> {compressed_size:,} bytes, {savings:.1f}% smaller)"
    )

    if bad_files:
        print(f"  WARNING: skipped {len(bad_files)} unreadable file(s):")
        for path, reason in bad_files:
            print(f"    {path}: {reason}")

    for path in readable_files:
        try:
            os.remove(path)
        except OSError:
            pass

    return len(all_jobs)


def merge_company_files(module, tenants, output_dir=OUTPUT_DIR):
    """Merge per-site files into one deduplicated file per company label."""
    grouped = {}
    for tenant_info in tenants:
        path = output_path(module, tenant_info, output_dir)
        grouped.setdefault(tenant_info["label"], []).append(path)

    merged_files = []
    for label, paths in grouped.items():
        jobs_by_url = {}
        merged_path = os.path.join(output_dir, f"{module.NAME}_{label}_jobs.json")
        for path in paths:
            if not os.path.exists(path):
                # Expected for any tenant that ended up with 0 jobs -
                # scrape_tenant() deliberately removes/never-creates its
                # file in that case. Not worth a warning.
                continue

            try:
                with open(path, "r", encoding="utf-8") as f:
                    jobs = json.load(f)
            except (OSError, ValueError) as e:
                print(f"  WARNING: skipped {path}: {e}")
                continue

            if not isinstance(jobs, list):
                print(f"  WARNING: skipped {path}: not a JSON list")
                continue

            for job in jobs:
                key = job.get("url") if isinstance(job, dict) else None
                if key is None:
                    key = json.dumps(job, sort_keys=True, ensure_ascii=False)
                jobs_by_url.setdefault(key, job)

        if not jobs_by_url:
            try:
                os.remove(merged_path)
            except OSError:
                pass
            continue

        save_jobs(list(jobs_by_url.values()), merged_path)
        merged_files.append(merged_path)

        for path in paths:
            try:
                os.remove(path)
            except OSError:
                pass

    return merged_files


def enrich_files(module, tenants, output_dir, deadline):
    """Let a module add to all its listed jobs at once, then write them back."""
    files = {}
    for tenant_info in tenants:
        path = output_path(module, tenant_info, output_dir)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                files[path] = json.load(f)

    module.add_descriptions([job for jobs in files.values() for job in jobs], deadline)

    for path, jobs in files.items():
        save_jobs(jobs, path)


def chunk_files(files, chunk_index, output_dir=OUTPUT_DIR, chunk_job_cap=CHUNK_JOB_CAP):
    """Chunk whole company files, allowing an oversized company chunk."""
    pending_files = []
    pending_jobs = 0

    for path in files:
        try:
            with open(path, "r", encoding="utf-8") as f:
                job_count = len(json.load(f))
        except (OSError, ValueError):
            continue

        if pending_files and pending_jobs + job_count > chunk_job_cap:
            flush_chunk(pending_files, chunk_index, output_dir)
            chunk_index += 1
            pending_files = []
            pending_jobs = 0

        pending_files.append(path)
        pending_jobs += job_count

    if pending_files:
        flush_chunk(pending_files, chunk_index, output_dir)


def merge_leftover_files(output_dir=OUTPUT_DIR, chunk_job_cap=CHUNK_JOB_CAP):
    """Sweep up any *_jobs.json files not yet folded into a chunk.
    Handy as a final pass after running scrapers, or standalone."""
    if not CHUNKING_ENABLED:
        print("Chunking disabled (CHUNKING_ENABLED=False) - leaving loose '*_jobs.json' files as-is.")
        return

    leftover_files = sorted(glob.glob(os.path.join(output_dir, "*_jobs.json")))

    if not leftover_files:
        print("No leftover '*_jobs.json' files found.")
        return

    next_index = _next_chunk_index(output_dir)
    pending_files = []
    pending_jobs = 0

    for path in leftover_files:
        try:
            with open(path, "r", encoding="utf-8") as f:
                jobs = json.load(f)
            count = len(jobs) if isinstance(jobs, list) else 0
        except (OSError, ValueError):
            count = 0

        pending_files.append(path)
        pending_jobs += count

        if pending_jobs >= chunk_job_cap:
            flush_chunk(pending_files, next_index, output_dir)
            next_index += 1
            pending_files = []
            pending_jobs = 0

    if pending_files:
        flush_chunk(pending_files, next_index, output_dir)


# ============================================================
# SCRAPE ONE TENANT (generic - drives any module's fetch_jobs loop)
# ============================================================

ERRORS = collections.Counter()  # why boards failed, printed after each scraper


def scrape_tenant(module, tenant_info, display, output_dir=OUTPUT_DIR, deadline=None):
    key = tenant_info["key"]
    label = tenant_info["label"]

    output_file = output_path(module, tenant_info, output_dir)

    display.update(key, label, collected=0, total=None, offset=0, state="RUNNING")

    all_jobs = []
    offset = 0
    seen_urls = set()
    pages = 0
    if deadline is None:
        deadline = min(RUN_DEADLINE, time.monotonic() + MAX_TENANT_SECONDS)
    known_total = None  # cache once known - a later page may omit/repeat it

    while True:
        if time.monotonic() >= deadline:
            print(f"{module.NAME} {label}: time limit, keeping {len(all_jobs):,} jobs")
            break

        result = module.fetch_jobs(tenant_info, offset)

        if result.get("error"):
            ERRORS[re.sub(r"\d{5,}|https?://\S+", "*", str(result["error"]))[:90]] += 1
            if all_jobs:
                save_jobs(all_jobs, output_file)
            display.finish(key, len(all_jobs), failed=True)
            return len(all_jobs)

        page = result.get("jobs") or []
        new_jobs = [j for j in page if j.get("url") is None or j["url"] not in seen_urls]
        seen_urls.update(j["url"] for j in new_jobs if j.get("url"))
        all_jobs.extend(new_jobs)
        pages += 1
        if pages % 25 == 0:
            print(f"{module.NAME} {label}: {pages} pages, {len(all_jobs):,} jobs")
        if page and not new_jobs:
            print(f"{module.NAME} {label}: page {pages} only repeated jobs, stopping")
            break
        if new_jobs:
            save_jobs(all_jobs, output_file)

        if result.get("total"):
            known_total = result.get("total")

        display.update(
            key, label,
            collected=len(all_jobs),
            total=known_total,
            offset=offset,
            state="RUNNING",
        )

        if result.get("done"):
            break

        if pages >= getattr(module, "MAX_PAGES", MAX_PAGES):
            print(f"{module.NAME} {label}: hit the page limit, stopping")
            break

        offset = result.get("next_offset", offset + len(result.get("jobs") or []))
        time.sleep(REQUEST_DELAY)

    if not all_jobs:
        # Nothing collected - either a genuinely empty board or a failure
        # with zero partial results. Don't leave a (possibly stale, from
        # a previous run) output file lying around for this tenant.
        try:
            if os.path.exists(output_file):
                os.remove(output_file)
        except OSError:
            pass

    display.finish(key, len(all_jobs), empty=(len(all_jobs) == 0))
    return len(all_jobs)


# ============================================================
# RUN ONE SCRAPER MODULE END-TO-END
# ============================================================

def run_scraper(module, tenants_file=None, output_dir=OUTPUT_DIR):
    """Run a scraper module (workdscrap or greenscrap) to completion:
    load its tenants, fan them out across a worker pool, show the live
    dashboard, chunk finished output, and print a summary."""

    # Prefer an explicit override, then the module's own declared tenants
    # file (e.g. data/ashby.json), and only fall back to the shared
    # data/tenants.json if the module hasn't been given its own file yet.
    # Loading every platform from the same shared file is what causes
    # each scraper to attempt companies that don't even belong to it.
    path = tenants_file or getattr(module, "TENANTS_FILE", None) or "data/tenants.json"

    if not os.path.exists(path):
        print(f"Tenants file not found: {path}")
        return

    tenants = module.load_tenants(path)

    if not tenants:
        print(f"No valid tenants found in {path}")
        return

    os.makedirs(output_dir, exist_ok=True)

    ERRORS.clear()
    net.COUNTS.clear()
    print(f"Loaded {len(tenants)} companies from {path}")
    print(f"Writing output to '{output_dir}/'\n")

    display = StatusDisplay(
        len(tenants),
        title=module.NAME,
        job_limit=getattr(module, "JOB_LIMIT", None),
    )
    display.start()

    summary = {}

    # A module's TIME_LIMIT is shared by all its tenants, counted from here.
    limit = getattr(module, "TIME_LIMIT", None)
    deadline = min(RUN_DEADLINE, time.monotonic() + limit) if limit else None

    try:
        with ThreadPoolExecutor(max_workers=getattr(module, "WORKERS", MAX_WORKERS)) as executor:
            futures = {
                executor.submit(scrape_tenant, module, tenant_info, display, output_dir, deadline): tenant_info
                for tenant_info in tenants
            }

            for future in as_completed(futures):
                tenant_info = futures[future]
                key = tenant_info["key"]
                label = tenant_info["label"]

                try:
                    count = future.result()
                except Exception as e:
                    ERRORS[f"crash {type(e).__name__}: {e}"[:90]] += 1
                    display.finish(key, 0, failed=True)
                    count = 0

                summary[label] = summary.get(label, 0) + count

            if hasattr(module, "add_descriptions"):
                enrich_files(module, tenants, output_dir, deadline or RUN_DEADLINE)

            merged_files = merge_company_files(module, tenants, output_dir)
            if CHUNKING_ENABLED:
                chunk_files(
                    merged_files,
                    _next_chunk_index(output_dir),
                    output_dir,
                )
    finally:
        display.stop()

    _print_summary(module.NAME, summary, output_dir)


def _print_summary(name, summary, output_dir):
    print()
    print("=" * 90)
    print(f"{name} FINISHED")
    print("=" * 90)

    print("=" * 90)
    print(f"Total jobs: {sum(summary.values())}")
    print(f"Companies:  {len(summary)}")
    print("=" * 90)

    for error, n in ERRORS.most_common(8):
        print(f"  failed {n:,}x: {error}")
    net.report()

    chunk_count = len(glob.glob(os.path.join(output_dir, "chunk_*.json.gz")))
    loose_count = len(glob.glob(os.path.join(output_dir, "*_jobs.json")))

    print(f"Chunks:      {chunk_count}")
    print(f"Loose files: {loose_count}")
    print("=" * 90)


# ============================================================
# MAIN
# ============================================================

def main():
    chosen = (sys.argv[1] if len(sys.argv) > 1 else SCRAPER).split(",")
    unknown = [name for name in chosen if name != "all" and name not in SCRAPERS]
    if unknown:
        raise SystemExit(f"Unknown scraper(s) {unknown}. Must be of {list(SCRAPERS)} or all.")

    tenants_file = None if SOURCE == "default" else SOURCE

    broken = []
    for name, module in SCRAPERS.items():
        if "all" in chosen or name in chosen:
            print("=" * 90)
            print(f"RUNNING {name.upper()} SCRAPER")
            print("=" * 90)
            try:
                run_scraper(module, tenants_file=tenants_file)
            except Exception:  # one broken scraper must not lose the others of its group
                traceback.print_exc()
                broken.append(name)
            print()
    if broken:
        print(f"BROKEN: {', '.join(broken)}")
    if broken and not glob.glob(os.path.join(OUTPUT_DIR, "*.gz")):
        raise SystemExit(1)


if __name__ == "__main__":
    main()