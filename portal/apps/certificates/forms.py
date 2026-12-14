
from django import forms
from django.contrib.auth import get_user_model

from apps.core.widgets import JalaliDateInput

from . import excel, images
from .models import (AppreciationType, CertTemplate, CourseScope, EduLevel, IssuerKind, LetterMode, LookupMode, Signer,
                     Stamp)
from .services import LETTER_SERIAL_MAX_DIGITS, clean_letter_serial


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
        self._sig = None

    def clean(self):
        data = super().clean()
        f = data.get("signature_file")
        if f:
            try:
                self._sig = images.process_signature(f, remove_white=data.get("remove_bg", True))
            except images.ImageProblem as exc:
                self.add_error("signature_file", str(exc))
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self._sig:
            obj.signature = self._sig
        if commit:
            obj.save()
        return obj


class StampForm(forms.ModelForm):
    """مهر یا نشان (مثل مهر اداره یا آرم): یک نام + یک تصویر. مثل امضا، زمینهٔ سفید خودکار حذف می‌شود."""

    image_file = forms.FileField(
        label="تصویر مهر یا نشان", required=False,
        help_text="عکس یا اسکن مهر روی کاغذ سفید هم کافی است؛ زمینهٔ سفید خودکار حذف می‌شود. PNG شفاف بهترین نتیجه را می‌دهد.",
    )
    remove_bg = forms.BooleanField(label="حذف خودکار زمینهٔ سفید", required=False, initial=True)

    class Meta:
        model = Stamp
        fields = ["name", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].widget.attrs.update(placeholder="مثلاً مهر اداره‌کل یا آرم آموزش‌وپرورش")
        if not (self.instance and self.instance.pk):
            self.fields["image_file"].required = True
        self._img = None

    def clean(self):
        data = super().clean()
        f = data.get("image_file")
        if f:
            try:
                self._img = images.process_signature(f, remove_white=data.get("remove_bg", True))
            except images.ImageProblem as exc:
                self.add_error("image_file", str(exc))
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self._img:
            obj.image = self._img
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
        self.fields["title"].widget.attrs.setdefault("placeholder", "مثلاً دورهٔ آموزشی هوش مصنوعی")
        self.fields["description"].widget.attrs.setdefault("placeholder", "توضیح کوتاه (اختیاری)")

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
    issuer_kind = forms.ChoiceField(label="صادرکننده", choices=IssuerKind.choices, initial=IssuerKind.INSTITUTE, required=False,
                                    help_text="دوره را یک مدرس برگزار کرده یا یک آموزشگاه/موسسه/اداره؟ نام آن را در «نام صادرکننده» بنویسید.")
    instructor_name = forms.CharField(label="آموزش‌دهنده", max_length=160, required=False,
                                      help_text="اختیاری؛ اگر دوره مدرس مشخصی ندارد خالی بگذارید.")
    executed_from = forms.DateField(label="شروع اجرای دوره", required=False, widget=JalaliDateInput())
    executed_to = forms.DateField(label="پایان اجرای دوره", required=False, widget=JalaliDateInput(),
                                  help_text="اگر دوره یک‌روزه بوده خالی بگذارید.")
    edu_level = forms.ChoiceField(label="مقطع آموزشی", choices=[("", "— مشخص نشده —")] + list(EduLevel.choices), required=False)
    course_scope = forms.ChoiceField(label="نوع دوره", choices=[("", "— مشخص نشده —")] + list(CourseScope.choices), required=False)
    appreciation_type = forms.ChoiceField(label="نوع تقدیرنامه", choices=[("", "— مشخص نشده —")] + list(AppreciationType.choices),
                                          required=False, help_text="تقدیرنامهٔ «اختصاصی» در فهرست عمومی گواهی‌ها نمایش داده نمی‌شود.")
    is_listed = forms.BooleanField(label="در فهرست عمومی گواهی‌های صادرشده نمایش داده شود", required=False, initial=True)
    issue_date = forms.DateField(label="تاریخ صدور (خودکار)", required=False, widget=JalaliDateInput(),
                                 help_text="خالی بگذارید تا سامانه در لحظهٔ فعال‌سازی، تاریخ همان روز را خودکار ثبت کند.")
    letter_mode = forms.ChoiceField(label="روش شمارهٔ نامه", choices=LetterMode.choices, required=False, initial=LetterMode.FIXED)
    letter_number = forms.CharField(
        label="شماره", max_length=60, required=False,
        help_text="شمارهٔ نامه؛ مثلاً ۵۵۶۵۷۵. اگر سریال نزنید همین چاپ می‌شود. اگر روش «از ستون اکسل» است، نام ستون را بنویسید.",
    )
    letter_serial = forms.CharField(
        label="سریال", max_length=LETTER_SERIAL_MAX_DIGITS + 3, required=False,
        help_text="اختیاری و فقط رقم. اگر بزنید، شمارهٔ نامه به شکل «شماره/سریال» چاپ می‌شود؛ مثلاً ۵۵۶۵۷۵/۲۱.",
    )
    letter_serial_increment = forms.BooleanField(
        label="سریال به ترتیب افزایش یابد", required=False,
        help_text="گواهی اول ۵۵۶۵۷۵/۲۱، دومی ۵۵۶۵۷۵/۲۲ و همین‌طور ادامه؛ شمارهٔ هر گواهی هنگام فعال‌سازی ثبت می‌شود.",
    )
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
        self._columns = list(columns)
        choices = [("", "— ندارد —")] + [(c, c) for c in columns]
        self.fields["national_col"].choices = choices
        self.fields["personnel_col"].choices = choices
        self.fields["letter_number"].widget.attrs.update(dir="ltr")
        self.fields["letter_serial"].widget.attrs.update(dir="ltr", inputmode="numeric", placeholder="۲۱")
        self.fields["name_pattern"].widget.attrs.update(placeholder="{نام} {نام خانوادگی}")

    def clean_letter_mode(self):
        return self.cleaned_data.get("letter_mode") or LetterMode.FIXED

    def clean_letter_number(self):
        return " ".join(str(self.cleaned_data.get("letter_number", "")).split())

    def clean_letter_serial(self):
        raw = str(self.cleaned_data.get("letter_serial", "") or "").strip()
        if not raw:
            return ""
        v = clean_letter_serial(raw)
        if not v:
            raise forms.ValidationError(f"سریال فقط عدد (حداکثر {LETTER_SERIAL_MAX_DIGITS} رقم) می‌تواند باشد.")
        return v

    def clean_issuer_kind(self):
        return self.cleaned_data.get("issuer_kind") or IssuerKind.INSTITUTE

    def clean_instructor_name(self):
        return " ".join(str(self.cleaned_data.get("instructor_name", "")).split())

    def clean(self):
        data = super().clean()
        a, b = data.get("executed_from"), data.get("executed_to")
        if a and b and b < a:
            self.add_error("executed_to", "پایان اجرا نمی‌تواند قبل از شروع اجرا باشد.")
        if data.get("letter_mode") == LetterMode.COLUMN:
            col = data.get("letter_number", "")
            if not col or col not in self._columns:
                self.add_error("letter_number", "برای روش «از ستون اکسل»، نام یکی از ستون‌های فایل را بنویسید.")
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
