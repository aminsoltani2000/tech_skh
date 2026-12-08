"""فرم‌های پایه: فیلتر عمومی لیست‌ها و فرم‌های داشبورد با محدودیت بر اساس نقش."""
from django import forms
from django.contrib.contenttypes.forms import BaseGenericInlineFormSet, generic_inlineformset_factory
from django.core.exceptions import ValidationError

from .models import Attachment, ContactChannel, PublishStatus
from .permissions import EDITABLE_BY_NON_ADMIN, head_group_ids, is_admin
from .widgets import JalaliDateInput, JalaliDateTimeInput


# ───────────────────────── فیلتر لیست‌های عمومی ─────────────────────────
class PublicFilterForm(forms.Form):
    """
    فرم GET برای جستجو/فیلتر/مرتب‌سازی. مقدار نامعتبر هرگز خطا نمی‌دهد؛ فقط نادیده گرفته می‌شود.
    مرتب‌سازی فقط از فهرست مجاز (sort_choices) پذیرفته می‌شود، نه ورودی خام کاربر.
    """

    q = forms.CharField(label="جستجو", required=False, max_length=100)

    LABELS = {
        "category": "دسته", "priority": "اولویت", "date_from": "از تاریخ", "date_to": "تا تاریخ", "phase": "وضعیت",
        "stage": "مقطع", "level": "سطح اجرا", "resource_type": "نوع محتوا", "course": "درس", "grade": "پایه",
        "study_field": "رشته", "resource_kind": "نوع منبع", "question_type": "نوع سؤال", "difficulty": "دشواری",
        "festival_type": "نوع", "year": "سال تحصیلی (شروع)", "active": "وضعیت فعالیت",
    }

    def __init__(self, data=None, *, sort_choices=(), **kwargs):
        super().__init__(data, **kwargs)
        for name, field in self.fields.items():
            if name in self.LABELS:
                field.label = self.LABELS[name]
            if isinstance(field, forms.DateField):
                field.widget = JalaliDateInput(attrs={"data-years-before": "8", "data-years-after": "1"})
        if sort_choices:
            self.fields["sort"] = forms.ChoiceField(label="مرتب‌سازی", required=False, choices=sort_choices)

    def clean_q(self):
        from .utils import normalize_fa

        return normalize_fa(self.cleaned_data.get("q"))

    def valid_values(self):
        """فقط مقدارهای معتبر و غیرخالی."""
        self.is_valid()
        return {k: v for k, v in self.cleaned_data.items() if v not in (None, "", [], ())}


class UnitFilterMixin(forms.Form):
    """فیلتر پنهان «دبیرخانه/گروه» برای لینک «مشاهدهٔ همه» در صفحهٔ دبیرخانه‌ها و گروه‌ها (بدون Query رندر)."""

    organization = forms.CharField(required=False, widget=forms.HiddenInput, max_length=180)
    group = forms.CharField(required=False, widget=forms.HiddenInput, max_length=180)


UNIT_LOOKUPS = {"organization": "organizations__slug", "group": "groups__slug"}


# ───────────────────────── فرم‌های داشبورد ─────────────────────────
ADMIN_ONLY_FIELDS = ("is_featured", "is_pinned", "published_at", "visibility")
_SELECT_RELATED = {"Course": ("stage",), "Grade": ("stage",), "Chapter": ("course",), "Group": ("stage",)}


class RoleAwareModelForm(forms.ModelForm):
    """
    ModelForm پایه برای داشبورد (ضد Mass-Assignment):
    * فیلدهای صریح در Meta.fields (هرگز __all__).
    * غیرمدیر: فیلدهای حساس حذف می‌شود، وضعیت فقط «پیش‌نویس/در انتظار تأیید»، اسلاگ پس از ایجاد قفل.
    * سرگروه: انتخاب گروه فقط از میان گروه‌های خودش.
    * Queryهای گزینه‌ها با select_related ساخته می‌شود تا رندر انتخابگرها N+1 نزند.
    """

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        admin = is_admin(user)
        if not admin:
            for name in ADMIN_ONLY_FIELDS:
                self.fields.pop(name, None)
            if "status" in self.fields:
                self.fields["status"].choices = [
                    c for c in PublishStatus.choices if c[0] in EDITABLE_BY_NON_ADMIN
                ]
            if "slug" in self.fields and self.instance.pk:
                self.fields["slug"].disabled = True
            if "groups" in self.fields and getattr(user, "role", None) == "group_head":
                self.fields["groups"].queryset = self.fields["groups"].queryset.filter(pk__in=head_group_ids(user))
        for field in self.fields.values():
            qs = getattr(field, "queryset", None)
            if qs is not None:
                related = _SELECT_RELATED.get(qs.model.__name__)
                if related:
                    field.queryset = qs.select_related(*related)
            if isinstance(field, forms.DateTimeField):
                field.widget = JalaliDateTimeInput()
                field.input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]
            elif isinstance(field, forms.DateField):
                field.widget = JalaliDateInput()

    def clean_slug(self):
        slug = self.cleaned_data.get("slug")
        model = type(self.instance)
        if slug and any(f.name == "deleted_at" for f in model._meta.get_fields()):
            clash = model._base_manager.filter(slug=slug, deleted_at__isnull=False).exclude(pk=self.instance.pk).first()
            if clash:
                raise ValidationError(
                    "این نشانی در اختیار یک مورد حذف‌شده («%(t)s») است که در سطل زباله مانده. "
                    "آن را از «سطل زباله» بازیابی یا برای همیشه حذف کنید، یا نشانی دیگری بنویسید.",
                    params={"t": str(clash)[:60]}, code="slug_in_trash",
                )
        return slug

    def clean_status(self):
        status = self.cleaned_data.get("status")
        if not is_admin(self.user) and status not in EDITABLE_BY_NON_ADMIN:
            raise ValidationError("فقط مدیر می‌تواند محتوا را منتشر یا بایگانی کند.")
        return status


# ───────────────────────── Formsetهای مشترک ─────────────────────────
class AttachmentFormSetBase(BaseGenericInlineFormSet):
    def clean(self):
        super().clean()
        primaries = [
            f for f in self.forms
            if f.cleaned_data and not f.cleaned_data.get("DELETE") and f.cleaned_data.get("is_primary")
        ]
        if len(primaries) > 1:
            raise ValidationError("فقط یک پیوست می‌تواند «فایل اصلی» باشد.")
        live = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(live) > 20:
            raise ValidationError("حداکثر ۲۰ پیوست برای هر مورد مجاز است.")


AttachmentFormSet = generic_inlineformset_factory(
    Attachment,
    form=forms.modelform_factory(
        Attachment, fields=("kind", "role", "title", "caption", "file", "external_url", "is_primary", "is_public", "order")
    ),
    formset=AttachmentFormSetBase,
    extra=1,
    can_delete=True,
)

ContactChannelFormSet = generic_inlineformset_factory(
    ContactChannel,
    fields=("channel_type", "value", "label", "is_public", "order"),
    extra=1,
    can_delete=True,
)


class StaticPageForm(RoleAwareModelForm):
    class Meta:
        from .models import StaticPage as _Page

        model = _Page
        fields = ["title", "slug", "lead", "body", "meta_description", "status", "visibility", "published_at"]
