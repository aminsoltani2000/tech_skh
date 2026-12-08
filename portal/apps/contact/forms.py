from django import forms
from django.core.exceptions import ValidationError

from apps.core.validators import iran_mobile_validator

from .models import ContactMessage


class ContactForm(forms.ModelForm):
    # honeypot: انسان نمی‌بیند و پر نمی‌کند؛ ربات‌ها پر می‌کنند
    website = forms.CharField(required=False, widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}), label="")

    class Meta:
        model = ContactMessage
        fields = ["full_name", "email", "phone", "subject", "message"]
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name", "maxlength": 150}),
            "email": forms.EmailInput(attrs={"autocomplete": "email", "dir": "ltr", "placeholder": "name@example.com"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel", "dir": "ltr", "maxlength": 11, "placeholder": "09123456789"}),
            "subject": forms.TextInput(attrs={"maxlength": 200}),
            "message": forms.Textarea(attrs={"rows": 4, "maxlength": 5000}),
        }

    def clean_phone(self):
        phone = (self.cleaned_data.get("phone") or "").strip()
        if phone:
            iran_mobile_validator(phone)
        return phone

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("email") and not cleaned.get("phone"):
            raise ValidationError("حداقل یکی از «ایمیل» یا «شمارهٔ همراه» را وارد کنید.")
        return cleaned

    @property
    def is_bot(self):
        return bool(self.cleaned_data.get("website"))
