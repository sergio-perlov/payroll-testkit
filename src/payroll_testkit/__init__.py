"""payroll-testkit: property-based and differential testing for payroll systems."""

from .adapters import FunctionSystem, HttpPayrollSystem, PayrollSystem
from .diff import Discrepancy, compare, format_report
from .model import PayLine, PayResult, Shift, Timesheet
from .oracle import ReferenceCalculator

__version__ = "0.1.0"

__all__ = [
    "Shift",
    "Timesheet",
    "PayLine",
    "PayResult",
    "ReferenceCalculator",
    "PayrollSystem",
    "FunctionSystem",
    "HttpPayrollSystem",
    "Discrepancy",
    "compare",
    "format_report",
]
