"""ReportController: management reports for a date range (FR14)."""
from datetime import date

from ..errors import NotFoundError, ValidationError
from ..models import Permission
from ..services.reports import Report, ReportResult
from ..services.support import AccessPolicy


class ReportController:
    def __init__(self, reports: list[Report], access: AccessPolicy) -> None:
        self._reports = {report.name: report for report in reports}
        self._access = access

    def list_reports(self) -> dict[str, str]:
        """Report names and titles, for the selection list."""
        return {name: report.title for name, report in self._reports.items()}

    def generate(self, admin_id: str, name: str, start: date, end: date) -> ReportResult:
        self._access.authorize(admin_id, Permission.VIEW_REPORTS)
        if start > end:
            raise ValidationError("The start date must not be after the end date.")
        if name not in self._reports:
            raise NotFoundError("Report not found.")
        return self._reports[name].generate(start, end)
