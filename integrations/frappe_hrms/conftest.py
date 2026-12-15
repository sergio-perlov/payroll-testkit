"""Fixtures for the Frappe HRMS integration. Skipped unless a lab site is configured:

    HRMS_URL=http://127.0.0.1:8000 HRMS_API_KEY=... HRMS_API_SECRET=... pytest integrations/frappe_hrms
"""

from __future__ import annotations

import os

import pytest
from hypothesis import HealthCheck, Phase, settings

from .client import FrappeClient
from .lab import ensure_lab
from .system import FrappeHrmsOvertime

# Hypothesis profiles for a live HRMS (every example is several real API calls):
#   hrms       - default: 15 examples per generated test, no deadline, shrink on failure
#   hrms-deep  - nightly: 300 examples, explain phase on, for bug hunting
#   hrms-quick - smoke: 3 examples
_common = dict(deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
               derandomize=False, print_blob=True)
settings.register_profile("hrms", max_examples=int(os.environ.get("HRMS_EXAMPLES", "15")), **_common)
settings.register_profile("hrms-deep", max_examples=300,
                          phases=[Phase.explicit, Phase.reuse, Phase.generate, Phase.target, Phase.shrink,
                                  Phase.explain], **_common)
settings.register_profile("hrms-quick", max_examples=3, **_common)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "hrms"))



@pytest.fixture(scope="session")
def hrms() -> FrappeHrmsOvertime:
    url, key, secret = (os.environ.get(v) for v in ("HRMS_URL", "HRMS_API_KEY", "HRMS_API_SECRET"))
    if not (url and key and secret):
        pytest.skip("Frappe HRMS lab not configured (set HRMS_URL, HRMS_API_KEY, HRMS_API_SECRET)")
    client = FrappeClient(url, key, secret)
    return FrappeHrmsOvertime(client, ensure_lab(client))
