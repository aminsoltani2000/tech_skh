import re

from django import forms

from .models import SmsSettings
from .services import normalize_phone, to_ascii_digits


class SmsSettingsForm(forms.ModelForm):
    api_key = forms.CharField(
        label="کلید API (X-API-KEY)", required=False, strip=True,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "off", "dir": "ltr", "spellcheck": "false"}),
    )
    clear_api_key = forms.BooleanField(label="کلید ذخیره‌شده پاک شود", required=False)

    class Meta:
        model = SmsSettings
        fields = ("enabled", "allow_staff_roles", "api_key", "template_id", "code_param")
        widgets = {
            "template_id": forms.NumberInput(attrs={"dir": "ltr", "min": 1}),
            "code_param": forms.TextInput(attrs={"dir": "ltr", "maxlength": 40}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.instance
        if inst.key_from_env:
            self.fields["api_key"].disabled = True
            self.fields["api_key"].help_text = "کلید از متغیر محیطی SMSIR_API_KEY خوانده می‌شود و از اینجا قابل تغییر نیست."
            del self.fields["clear_api_key"]
        else:
            self.fields["api_key"].help_text = (
                f"کلید فعلی: {inst.masked_key}. برای نگه‌داشتن آن خالی بگذارید." if inst.api_key
                else "از پنل sms.ir ‹ توسعه‌دهندگان ‹ کلید API بسازید و اینجا بچسبانید."
            )
        self.fields["template_id"].help_text = "در پنل sms.ir یک «قالب ارسال سریع (Verify)» بسازید؛ مثلاً: کد ورود شما: #Code#"
        self.fields["code_param"].help_text = "نام متغیر داخل قالب بدون علامت #؛ برای #Code# بنویسید Code."
        self.fields["allow_staff_roles"].help_text = (
            "همکارانی که مدیر برایشان گذرواژه نگذاشته، همیشه می‌توانند با پیامک وارد شوند (نیازی به این تیک نیست). "
            "این تیک فقط دربارهٔ همکارانی است که گذرواژه هم دارند؛ پیشنهاد: خاموش، چون پیامک در برابر سیم‌کارت‌دزدی ضعیف‌تر از گذرواژهٔ قوی است."
        )

    def clean_api_key(self):
        value = (self.cleaned_data.get("api_key") or "").strip()
        if self.instance.key_from_env:
            return self.instance.api_key
        if not value:
            return self.instance.api_key  # خالی = بدون تغییر
        if not re.fullmatch(r"[A-Za-z0-9_\-=+/.]{16,200}", value):
            raise forms.ValidationError("قالب کلید API معتبر نیست؛ آن را دوباره از پنل کپی کنید.")
        return value

    def clean_code_param(self):
        value = (self.cleaned_data.get("code_param") or "").strip().strip("#")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", value):
            raise forms.ValidationError("فقط حرف و عدد انگلیسی (مثل Code) و بدون فاصله.")
        return value

    def clean_template_id(self):
        value = self.cleaned_data.get("template_id")
        if value is not None and value < 1:
            raise forms.ValidationError("شمارهٔ قالب معتبر نیست.")
        return value

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("clear_api_key") and not self.instance.key_from_env:
            cleaned["api_key"] = ""
        key = self.instance.effective_api_key if self.instance.key_from_env else cleaned.get("api_key", "")
        if cleaned.get("enabled") and not (key and cleaned.get("template_id")):
            raise forms.ValidationError("برای روشن‌کردن ورود با پیامک، کلید API و شمارهٔ قالب باید پر باشند.")
        return cleaned

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self.cleaned_data.get("clear_api_key") and not obj.key_from_env:
            obj.api_key = ""
        if commit:
            obj.save()
        return obj


class PhoneForm(forms.Form):
    phone = forms.CharField(label="شمارهٔ همراه", max_length=20)

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        if not phone:
            raise forms.ValidationError("شمارهٔ همراه را به‌صورت ۰۹۱۲۳۴۵۶۷۸۹ وارد کنید.")
        return phone


class CodeForm(forms.Form):
    code = forms.CharField(label="کد تأیید", max_length=12)

    def clean_code(self):
        code = to_ascii_digits(self.cleaned_data["code"]).replace(" ", "")
        if not code.isdigit():
            raise forms.ValidationError("کد فقط شامل رقم است.")
        return code


class TestSendForm(forms.Form):
    phone = forms.CharField(label="شمارهٔ همراه برای پیامک آزمایشی", max_length=20)

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        if not phone:
            raise forms.ValidationError("شمارهٔ همراه معتبر نیست.")
        return phone
