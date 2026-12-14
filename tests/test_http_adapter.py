import json
import threading
from datetime import datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from payroll_testkit import HttpPayrollSystem, PayResult, ReferenceCalculator, Shift, Timesheet
from payroll_testkit.properties import check_matches_oracle
from payroll_testkit.rules import WeeklyOvertime


class FakePayrollApi(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        gross = (Decimal(body["minutes"]) / 60 * Decimal(body["rate"])).quantize(Decimal("0.01"))
        payload = json.dumps({"gross": str(gross), "net": str(gross)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


@pytest.fixture
def api_url():
    server = HTTPServer(("127.0.0.1", 0), FakePayrollApi)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/calculate"
    server.shutdown()


def test_http_adapter_round_trip(api_url):
    system = HttpPayrollSystem(
        url=api_url,
        to_request=lambda ts: {"minutes": ts.total_minutes, "rate": str(ts.hourly_rate)},
        from_response=lambda data: PayResult(gross=Decimal(data["gross"]), net=Decimal(data["net"])),
    )
    ts = Timesheet("E-1", Decimal("25.00"), (Shift(datetime(2026, 1, 5, 9), datetime(2026, 1, 5, 17)),))
    assert system.calculate(ts).gross == Decimal("200.00")

    # The fake API ignores overtime; only gross/net are compared because it returns no lines.
    long_week = Timesheet("E-1", Decimal("25.00"), (Shift(datetime(2026, 1, 5, 0), datetime(2026, 1, 7, 2)),))
    with pytest.raises(AssertionError, match="GROSS"):
        check_matches_oracle(system, ReferenceCalculator(WeeklyOvertime()), long_week)
