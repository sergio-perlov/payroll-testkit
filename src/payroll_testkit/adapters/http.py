"""Call a payroll system over HTTP/JSON. Uses only the standard library.

You provide two small mapping functions, because every API has its own JSON shape:
``to_request`` builds the request body from a Timesheet, ``from_response`` builds a PayResult.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..model import PayResult, Timesheet


@dataclass(frozen=True)
class HttpPayrollSystem:
    url: str
    to_request: Callable[[Timesheet], dict[str, Any]]
    from_response: Callable[[dict[str, Any]], PayResult]
    headers: dict[str, str] = field(default_factory=dict)
    timeout: float = 30.0

    def calculate(self, timesheet: Timesheet) -> PayResult:
        body = json.dumps(self.to_request(timesheet)).encode()
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", **self.headers},
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return self.from_response(json.loads(response.read()))
