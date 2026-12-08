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

    invite = forms.BooleanField(
        label="کاربر خودش گذرواژه را تعیین کند", required=False,
        help_text="گذرواژه را وارد نکنید؛ پس از ذخیره یک لینک یک‌بارمصرف می‌سازیم که برای کاربر می‌فرستید.",
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone", "role", "is_active")
        help_texts = {
            "username": "فقط حروف انگلیسی، عدد و @ . + - _ (برای ورود به سامانه).",
            "phone": "اختیاری؛ شمارهٔ همراه ۱۱ رقمی (۰۹…) برای ورود با کد پیامکی.",
            "role": "نقش، دسترسی کاربر را تعیین می‌کند (راهنما در کادر کناری).",
        }

    def __init__(self, *args, acting_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.acting_user = acting_user
        self.fields["role"].choices = Role.choices
        self.fields["is_active"].label = "حساب فعال است"
        self.fields["first_name"].label = "نام"
        self.fields["last_name"].label = "نام خانوادگی"
        if self.instance.pk:
            del self.fields["invite"]  # دعوت فقط هنگام ساخت؛ برای کاربر موجود «ساخت لینک بازنشانی» هست

    @property
    def editing_self(self):
        return bool(self.instance.pk and self.acting_user and self.instance.pk == self.acting_user.pk)

    def _is_last_active_admin(self):
        """آیا کاربرِ در حال ویرایش، تنها مدیر فعالِ سامانه است؟"""
        inst = self.instance
        if not (inst.pk and inst.role == Role.ADMIN and inst.is_active):
            return False
        return not User.objects.filter(role=Role.ADMIN, is_active=True).exclude(pk=inst.pk).exists()

    def clean_role(self):
        role = self.cleaned_data["role"]
        if self.editing_self and role != Role.ADMIN:
            raise forms.ValidationError("نقش مدیری خودتان را نمی‌توانید کاهش دهید.")
        if role != Role.ADMIN and self._is_last_active_admin():
            raise forms.ValidationError("این آخرین مدیر فعال است؛ ابتدا مدیر دیگری بسازید.")
        return role

    def clean_is_active(self):
        active = self.cleaned_data["is_active"]
        if self.editing_self and not active:
            raise forms.ValidationError("حساب خودتان را نمی‌توانید غیرفعال کنید.")
        if not active and self._is_last_active_admin():
            raise forms.ValidationError("این آخرین مدیر فعال است و غیرفعال نمی‌شود.")
        return active

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1", ""), cleaned.get("password2", "")
        invite = bool(cleaned.get("invite"))
        if invite and (p1 or p2):
            self.add_error("invite", "یا گذرواژه بنویسید یا گزینهٔ «کاربر خودش تعیین کند» را بزنید، نه هر دو.")
            return cleaned
        if not self.instance.pk and not p1 and not invite:
            self.add_error("password1", "برای کاربر جدید گذرواژه بنویسید یا گزینهٔ «کاربر خودش گذرواژه را تعیین کند» را بزنید.")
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
        elif self.cleaned_data.get("invite") and not user.pk:
            user.set_unusable_password()  # تا کاربر از لینک دعوت گذرواژه بگذارد
        if commit:
            user.save()
            self.save_m2m()
        return user
