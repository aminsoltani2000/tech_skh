from django import forms
from django.contrib.auth import password_validation

from apps.accounts.models import Role, User


class UserForm(forms.ModelForm):
    """ایجاد/ویرایش کاربر توسط مدیر. نقش تنها منبع دسترسی است؛ مدیر نمی‌تواند خودش را قفل کند."""

    password1 = forms.CharField(
        label="گذرواژه", required=False, strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="هنگام ویرایش، خالی بگذارید تا تغییر نکند.",
    )
    password2 = forms.CharField(
        label="تکرار گذرواژه", required=False, strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone", "role", "is_active")

    def __init__(self, *args, acting_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.acting_user = acting_user
        self.fields["role"].choices = Role.choices
        self.fields["is_active"].label = "حساب فعال است"

    @property
    def editing_self(self):
        return bool(self.instance.pk and self.acting_user and self.instance.pk == self.acting_user.pk)

    def clean_role(self):
        role = self.cleaned_data["role"]
        if self.editing_self and role != Role.ADMIN:
            raise forms.ValidationError("نقش مدیری خودتان را نمی‌توانید کاهش دهید.")
        return role

    def clean_is_active(self):
        active = self.cleaned_data["is_active"]
        if self.editing_self and not active:
            raise forms.ValidationError("حساب خودتان را نمی‌توانید غیرفعال کنید.")
        return active

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1", ""), cleaned.get("password2", "")
        if not self.instance.pk and not p1:
            self.add_error("password1", "برای کاربر جدید گذرواژه الزامی است.")
        if p1 or p2:
            if p1 != p2:
                self.add_error("password2", "دو گذرواژه یکسان نیستند.")
            else:
                try:
                    password_validation.validate_password(p1, self.instance)
                except forms.ValidationError as e:
                    self.add_error("password1", e)
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get("password1"):
            user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
            self.save_m2m()
        return user
