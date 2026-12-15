"""Fixtures for the Frappe HRMS integration. Skipped unless a lab site is configured:

    HRMS_URL=http://127.0.0.1:8000 HRMS_API_KEY=... HRMS_API_SECRET=... pytest integrations/frappe_hrms
"""

from __future__ import annotations

import os

import pytest

from .client import FrappeClient
from .lab import ensure_lab
from .system import FrappeHrmsOvertime


@pytest.fixture(scope="session")
def hrms() -> FrappeHrmsOvertime:
    url, key, secret = (os.environ.get(v) for v in ("HRMS_URL", "HRMS_API_KEY", "HRMS_API_SECRET"))
    if not (url and key and secret):
        pytest.skip("Frappe HRMS lab not configured (set HRMS_URL, HRMS_API_KEY, HRMS_API_SECRET)")
    client = FrappeClient(url, key, secret)
    return FrappeHrmsOvertime(client, ensure_lab(client))
