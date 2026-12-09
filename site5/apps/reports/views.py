from apps.core.forms import UNIT_LOOKUPS
from apps.core.views.public import MembersOnlyMixin, PublicDetailView, PublicListView

from .forms import ReportFilterForm
from .selectors import public_report_list, report_detail_queryset


class ReportListView(MembersOnlyMixin, PublicListView):
    """گزارش‌ها فقط برای کاربران واردشده؛ بنابراین کش مشترک ندارد."""

    page_title = "گزارش‌ها"
    pagination_key = "reports"
    filter_form_class = ReportFilterForm
    filter_lookups = {**UNIT_LOOKUPS, "year": "academic_year__start_year"}
    search_fields = ("title", "summary")
    sort_options = {"newest": ("-report_date", "-published_at", "-id")}

    def get_base_queryset(self):
        return public_report_list(self.request.user)


class ReportDetailView(MembersOnlyMixin, PublicDetailView):
    template_name = "reports/detail.html"

    def get_queryset(self):
        return report_detail_queryset(self.request.user)
