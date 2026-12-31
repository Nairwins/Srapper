"""isolved Hire: ApplicantPro under its own domain."""
from . import applicantproscrap
from .applicantproscrap import TIME_LIMIT, fetch_jobs  # noqa: F401

NAME = "ISOLVED"
TENANTS_FILE = "data/isolved.json"


def load_tenants(path):
    return applicantproscrap.load_tenants(path, "isolvedhire.com")


def add_descriptions(jobs, deadline):
    applicantproscrap.add_descriptions(jobs, deadline, NAME)
