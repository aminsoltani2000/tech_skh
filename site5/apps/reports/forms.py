from django import forms

from apps.core.forms import PublicFilterForm, RoleAwareModelForm, UnitFilterMixin

from .models import Report, ReportCategory


class ReportFilterForm(UnitFilterMixin, PublicFilterForm):
    category = forms.ModelChoiceField(ReportCategory.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ دسته‌ها")
    year = forms.IntegerField(required=False, min_value=1300, max_value=1600)


class ReportForm(RoleAwareModelForm):
    class Meta:
        model = Report
        fields = [
            "title", "subtitle", "slug", "summary", "body", "category", "academic_year", "report_date", "author",
            "tags", "organizations", "groups", "status", "visibility", "published_at",
        ]
