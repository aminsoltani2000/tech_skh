from django import forms

from apps.core.forms import PublicFilterForm, RoleAwareModelForm, UnitFilterMixin

from .models import News, NewsCategory, NewsPriority


class NewsFilterForm(UnitFilterMixin, PublicFilterForm):
    category = forms.ModelChoiceField(
        NewsCategory.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همه دسته‌ها"
    )
    priority = forms.ChoiceField(choices=[("", "همهٔ اولویت‌ها"), *NewsPriority.choices], required=False)
    date_from = forms.DateField(required=False)
    date_to = forms.DateField(required=False)


class NewsForm(RoleAwareModelForm):
    class Meta:
        model = News
        fields = [
            "title", "subtitle", "slug", "summary", "body", "cover_image", "cover_alt", "category", "priority",
            "is_pinned", "is_featured", "author", "tags", "organizations", "groups", "stages",
            "status", "visibility", "published_at", "meta_title", "meta_description",
        ]
