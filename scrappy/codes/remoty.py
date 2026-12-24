import re




def is_remote(locations, title=None, ats_remote_flag=None):
    """
    Decide whether a job is remote.
    """
    if ats_remote_flag is not None:
        return bool(ats_remote_flag)

    locations = (locations or "")
    title = (title or "")

    return bool(
        "remote" in locations.lower()
        or "remote" in title.lower()
    )


_HYBRID = re.compile(r"\bhybrid\b", re.I)
# a title needs more than the word: "Hybrid Cloud Engineer" is not a hybrid job
_HYBRID_TITLE = re.compile(r"[(\[|]\s*hybrid\b|\bhybrid\s*[)\]]|[-–—,]\s*hybrid\s*$|^\s*hybrid\s*[-–—:|]", re.I)


def remote_type(stated=None, location=None, title=None, remote=False):
    """-> "remote" | "hybrid" | None (on-site, or not said).
    stated: the ATS's own workplace type, it wins over everything else."""
    said = re.sub(r"[^a-z]", "", stated.lower()) if isinstance(stated, str) else ""
    if "hybrid" in said:
        return "hybrid"
    if said in ("onsite", "inoffice", "office"):
        return None
    if said == "remote":
        return "remote"
    if _HYBRID.search(location or "") or _HYBRID_TITLE.search(title or ""):
        return "hybrid"
    return "remote" if remote else None


def set_remote_type(job, *args, **kwargs):
    """saves "remote_type" and keeps "remote" meaning fully remote"""
    found = remote_type(*args, remote=job.get("remote"), **kwargs)
    if found:
        job["remote_type"] = found
    if "remote" in job or found:
        job["remote"] = found == "remote"
    return job
