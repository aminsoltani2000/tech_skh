from django import forms
from django.contrib.contenttypes.forms import BaseGenericInlineFormSet  # noqa: F401
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from apps.core.forms import PublicFilterForm, RoleAwareModelForm, UnitFilterMixin
from apps.curriculum.models import Stage
from apps.people.models import Person
from apps.people.services import clean_name, get_or_create_person

from .models import ExecutionLevel, Webinar, WebinarParticipant, WebinarPhase


class WebinarFilterForm(UnitFilterMixin, PublicFilterForm):
    phase = forms.ChoiceField(choices=[("", "همهٔ وضعیت‌ها"), *WebinarPhase.choices], required=False)
    stage = forms.ModelChoiceField(Stage.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ مقاطع")
    level = forms.ChoiceField(choices=[("", "همهٔ سطوح"), *ExecutionLevel.choices], required=False)


class WebinarForm(RoleAwareModelForm):
    class Meta:
        model = Webinar
        fields = [
            "title", "subtitle", "slug", "summary", "body", "cover_image", "cover_alt", "starts_at", "ends_at",
            "execution_level", "audience", "capacity", "registration_url", "join_url", "is_canceled", "cancel_reason",
            "stages", "author", "tags", "organizations", "groups", "is_featured",
            "status", "visibility", "published_at", "meta_title", "meta_description",
        ]


class ParticipantForm(forms.ModelForm):
    """
    مدرس/مجری: یا از فهرست افراد انتخاب می‌شود، یا نام و نام خانوادگی تایپ می‌شود (فرد جدید خودکار ساخته می‌شود؛
    اگر فردِ هم‌نام وجود داشته باشد همان استفاده می‌شود). نیازی به ثبت قبلی توسط مدیر نیست.
    """

    first_name = forms.CharField(label="یا نام فرد جدید", required=False, max_length=100)
    last_name = forms.CharField(label="نام خانوادگی", required=False, max_length=100)

    class Meta:
        model = WebinarParticipant
        fields = ("person", "role", "order")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        person = self.fields["person"]
        person.required = False
        person.label = "شخص (از فهرست)"
        person.empty_label = "— انتخاب از فهرست —"
        person.label_from_instance = lambda p: f"{p.full_name} — {p.title}" if p.title else p.full_name
        self.fields["order"].required = False
        self.fields["order"].help_text = "عدد کوچک‌تر بالاتر نمایش داده می‌شود (خالی = ۰)."
        self.order_fields(["person", "first_name", "last_name", "role", "order"])
        self.new_name = None  # (نام، فامیل) فردِ تایپ‌شده
        self.existing_person = None  # فردِ هم‌نامِ موجود، اگر باشد

    def clean_order(self):
        return self.cleaned_data.get("order") or 0

    def has_changed(self):
        """
        ردیفِ تازه‌ای که فقط کادر «ترتیب» آن پاک شده (خالی)، «ردیف خالی» است و نادیده گرفته می‌شود
        (وگرنه پاک‌کردنِ عدد ۰ در یک ردیف اضافی خطای ۴۰۰ می‌داد). اگر عددِ غیرصفر تایپ شده باشد یا ردیف قبلاً
        ذخیره شده باشد، تغییر واقعی است.
        """
        if self.instance.pk:
            return super().has_changed()
        changed = set(self.changed_data)
        if not str(self.data.get(self.add_prefix("order"), "")).strip():
            changed.discard("order")
        return bool(changed)

    def clean(self):
        cleaned = super().clean()
        first, last = clean_name(cleaned.get("first_name")), clean_name(cleaned.get("last_name"))
        if first or last:
            if not (first and last):
                self.add_error("last_name" if first else "first_name", "هر دو، نام و نام خانوادگی، را بنویسید.")
            else:
                self.new_name = (first, last)
                self.existing_person = Person.objects.filter(
                    first_name=first, last_name=last, is_active=True
                ).order_by("pk").first()
        elif not cleaned.get("person") and self.has_changed():
            raise ValidationError("برای این ردیف یک نفر از فهرست انتخاب کنید یا نام و نام خانوادگی بنویسید.")
        return cleaned

    @property
    def person_key(self):
        """کلید یکتاییِ فرد در این ردیف (برای تشخیص تکراری بودن در یک وبینار)."""
        if self.new_name:
            return self.existing_person.pk if self.existing_person else ("new", *self.new_name)
        person = self.cleaned_data.get("person")
        return person.pk if person else None

    def save(self, commit=True):
        if not self.errors and self.new_name:
            self.instance.person = self.existing_person or get_or_create_person(*self.new_name)
        return super().save(commit)


class BaseParticipantFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        seen = set()
        for form in self.forms:
            if not getattr(form, "cleaned_data", None) or form.errors:
                continue
            if self.can_delete and self._should_delete_form(form):
                continue
            key = form.person_key
            if key is None:
                continue
            pair = (key, form.cleaned_data.get("role"))
            if pair in seen:
                raise ValidationError("یک نفر را نمی‌توان با یک نقش دوبار در یک وبینار ثبت کرد.")
            seen.add(pair)


ParticipantFormSet = inlineformset_factory(
    Webinar, WebinarParticipant, form=ParticipantForm, formset=BaseParticipantFormSet,
    fields=("person", "role", "order"), extra=1, can_delete=True,
)
