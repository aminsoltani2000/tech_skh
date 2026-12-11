
from django import forms
from django.contrib.auth import get_user_model

from apps.core.widgets import JalaliDateInput

from . import excel, images
from .models import CertTemplate, LookupMode, Signer


class TemplateForm(forms.ModelForm):
    background_file = forms.FileField(
        label="تصویر پس‌زمینهٔ گواهی", required=False,
        help_text="PNG یا JPG، حداکثر ۱۰ مگابایت. بهتر است اندازهٔ A4 افقی (۳۵۰۸×۲۴۸۰) یا عمودی باشد. متن‌ها را بعداً در طراح روی آن می‌گذارید.",
    )

    class Meta:
        model = CertTemplate
        fields = ["title", "kind", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].widget.attrs.update(placeholder="مثلاً «تقدیرنامهٔ معلم نمونه»")
        if not (self.instance and self.instance.pk):
            self.fields["background_file"].required = True
        self._bg = None

    def clean_background_file(self):
        f = self.cleaned_data.get("background_file")
        if not f:
            return None
        try:
            self._bg = images.process_background(f)
        except images.ImageProblem as exc:
            raise forms.ValidationError(str(exc)) from None
        return f

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self._bg:
            content, w, h = self._bg
            obj.background = content
            obj.width_px, obj.height_px = w, h
            obj.version = (obj.version or 0) + 1
        if commit:
            obj.save()
        return obj


class SignerForm(forms.ModelForm):
    signature_file = forms.FileField(
        label="تصویر امضا", required=False,
        help_text="عکس یا اسکن امضا روی کاغذ سفید هم کافی است؛ زمینهٔ سفید خودکار حذف می‌شود. PNG شفاف بهترین نتیجه را می‌دهد.",
    )
    stamp_file = forms.FileField(label="تصویر مهر (اختیاری)", required=False)
    remove_bg = forms.BooleanField(label="حذف خودکار زمینهٔ سفید", required=False, initial=True)

    class Meta:
        model = Signer
        fields = ["name", "title", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].widget.attrs.update(placeholder="مثلاً دکتر علی محمدی")
        self.fields["title"].widget.attrs.update(placeholder="مثلاً مدیرکل آموزش‌وپرورش خراسان جنوبی")
        if not (self.instance and self.instance.pk):
            self.fields["signature_file"].required = True
        self._sig = self._stamp = None

    def _process(self, name):
        f = self.cleaned_data.get(name)
        if not f:
            return None
        try:
            return images.process_signature(f, remove_white=self.cleaned_data.get("remove_bg", True))
        except images.ImageProblem as exc:
            self.add_error(name, str(exc))
            return None

    def clean(self):
        data = super().clean()
        self._sig = self._process("signature_file")
        self._stamp = self._process("stamp_file")
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self._sig:
            obj.signature = self._sig
        if self._stamp:
            obj.stamp = self._stamp
        if commit:
            obj.save()
        return obj


def _parse_excel(form, field="excel_file"):
    f = form.cleaned_data.get(field)
    if not f:
        return None
    from django.conf import settings

    try:
        return excel.parse_upload(f, max_rows=int(getattr(settings, "CERT_MAX_ROWS", 2000)))
    except excel.ExcelError as exc:
        form.add_error(field, str(exc))
        return None


class JobCreateForm(forms.Form):
    title = forms.CharField(label="عنوان پروژه", max_length=200,
                            help_text="مثلاً «دورهٔ آموزشی هوش مصنوعی»؛ در گواهی با {عنوان گواهی} چاپ می‌شود.")
    description = forms.CharField(label="توضیحات", max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    template = forms.ModelChoiceField(label="قالب", queryset=CertTemplate.objects.none(), empty_label="— بعداً انتخاب می‌کنم —", required=False)
    excel_file = forms.FileField(
        label="فایل اکسل افراد",
        help_text="xlsx یا csv؛ سطر اول = نام ستون‌ها (مثلاً نام، نام خانوادگی، کد ملی، شمارهٔ پرسنلی). "
                  "حداقل یکی از «کد ملی» یا «شمارهٔ پرسنلی» لازم است. حداکثر ۵ مگابایت.",
    )

    def __init__(self, *args, templates=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["template"].queryset = templates if templates is not None else CertTemplate.objects.none()
        self.fields["template"].label_from_instance = lambda t: f"{t.title} ({t.get_kind_display()})"
        self.parsed = None

    def clean(self):
        data = super().clean()
        self.parsed = _parse_excel(self)
        if self.parsed:
            cols = self.parsed[0]
            nat, per = excel.detect_identifier_columns(cols)
            if not (nat or per):
                self.add_error("excel_file", "در فایل ستونی با عنوان «کد ملی» یا «شمارهٔ پرسنلی» پیدا نشد؛ حداقل یکی از این دو لازم است.")
        return data


class ExcelReplaceForm(forms.Form):
    excel_file = forms.FileField(label="فایل اکسل جدید")

    def clean(self):
        data = super().clean()
        self.parsed = _parse_excel(self)
        return data


class JobSettingsForm(forms.Form):
    title = forms.CharField(label="عنوان", max_length=200)
    description = forms.CharField(label="توضیحات", max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    issuer_name = forms.CharField(label="نام صادرکننده", max_length=160, required=False,
                                  help_text="در صفحهٔ استعلام QR نمایش داده می‌شود؛ مثلاً «اداره‌کل آموزش‌وپرورش خراسان جنوبی».")
    issue_date = forms.DateField(label="تاریخ صدور", widget=JalaliDateInput())
    serial_prefix = forms.CharField(
        label="پیشوند شماره گواهی", max_length=16, required=False,
        help_text="مثلاً CERT-1405- ؛ شماره‌ها پیشوند + ۰۰۰۱، ۰۰۰۲ و ... می‌شوند.",
    )
    serial_start = forms.IntegerField(label="شروع شماره‌گذاری", min_value=0, max_value=9_999_999, initial=1)
    name_pattern = forms.CharField(
        label="الگوی نام صاحب گواهی", max_length=200, required=False,
        help_text="برای فهرست، جستجو و نام فایل‌ها و صفحهٔ استعلام؛ مثلاً {نام} {نام خانوادگی}",
    )
    national_col = forms.ChoiceField(label="ستون کد ملی", required=False)
    personnel_col = forms.ChoiceField(label="ستون شمارهٔ پرسنلی", required=False,
                                      help_text="حداقل یکی از این دو ستون باید مشخص باشد؛ هر دو هم می‌تواند باشد و هرکدام جدا بررسی یکتایی می‌شود.")
    lookup_mode = forms.ChoiceField(label="روش دریافت گواهی توسط فرد", choices=LookupMode.choices)
    ignore_warnings = forms.BooleanField(label="چشم‌پوشی از هشدارها (خطاها همچنان مانع صدور‌اند)", required=False)

    def __init__(self, *args, columns=(), **kwargs):
        super().__init__(*args, **kwargs)
        choices = [("", "— ندارد —")] + [(c, c) for c in columns]
        self.fields["national_col"].choices = choices
        self.fields["personnel_col"].choices = choices
        self.fields["serial_prefix"].widget.attrs.update(dir="ltr", placeholder="CERT-1405-")
        self.fields["name_pattern"].widget.attrs.update(placeholder="{نام} {نام خانوادگی}")

    def clean_serial_prefix(self):
        p = self.cleaned_data.get("serial_prefix", "")
        if p and not all(ch.isascii() and (ch.isalnum() or ch in "-_/") for ch in p):
            raise forms.ValidationError("پیشوند فقط حروف و ارقام انگلیسی و - _ / می‌تواند باشد.")
        return p

    def clean(self):
        data = super().clean()
        nat, per = data.get("national_col"), data.get("personnel_col")
        if nat and per and nat == per:
            self.add_error("personnel_col", "کد ملی و شمارهٔ پرسنلی نمی‌توانند یک ستون باشند.")
        if not (nat or per):
            self.add_error("national_col", "حداقل یکی از ستون‌های «کد ملی» یا «شمارهٔ پرسنلی» را مشخص کنید.")
        return data


class RowEditForm(forms.Form):
    """ویرایش یک ردیف افراد؛ فیلدها همان ستون‌های فایل‌اند."""

    def __init__(self, *args, columns=(), initial_data=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.col_names = list(columns)
        for i, c in enumerate(columns):
            self.fields[f"c{i}"] = forms.CharField(label=c, required=False, max_length=500,
                                                   initial=(initial_data or {}).get(c, ""))

    def values(self):
        return {c: self.cleaned_data.get(f"c{i}", "") for i, c in enumerate(self.col_names)}
