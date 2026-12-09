from django import forms
from django.contrib.auth import password_validation

from apps.accounts.models import ASSIGNABLE_ROLES, Role, User
from .registry import assignable_modules


class UserForm(forms.ModelForm):
    """
    ایجاد/ویرایش کاربر توسط مدیر.
    * نوع حساب: «مدیر سایت» (همه‌چیز) یا «همکار پنل» (فقط بخش‌های تیک‌خورده).
    * ورود: با گذرواژه، یا بدون گذرواژه با شمارهٔ همراه و کد پیامکی، یا لینک دعوت.
    * مدیر نمی‌تواند خودش را قفل کند.
    """

    module_perms = forms.MultipleChoiceField(
        label="بخش‌های مجاز", required=False, choices=(), widget=forms.CheckboxSelectMultiple,
    )
    password1 = forms.CharField(
        label="گذرواژه (اختیاری)", required=False, strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="می‌توانید خالی بگذارید؛ اگر شمارهٔ همراه ثبت شده باشد، کاربر با کد پیامکی وارد می‌شود. هنگام ویرایش، خالی = بدون تغییر.",
    )
    password2 = forms.CharField(
        label="تکرار گذرواژه", required=False, strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    invite = forms.BooleanField(
        label="کاربر خودش گذرواژه را تعیین کند", required=False,
        help_text="گذرواژه را وارد نکنید؛ پس از ذخیره یک لینک یک‌بارمصرف می‌سازیم که برای کاربر می‌فرستید.",
    )
    clear_password = forms.BooleanField(
        label="گذرواژه حذف شود (کاربر فقط با پیامک وارد شود)", required=False,
        help_text="نیازمند شمارهٔ همراه. برای مدیر سایت مجاز نیست.",
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone", "title", "role",
                  "module_perms", "can_publish", "is_active")
        help_texts = {
            "username": "فقط حروف انگلیسی، عدد و @ . + - _ (نام ورود به سامانه).",
            "phone": "شمارهٔ همراه ۱۱ رقمی (۰۹…). برای ورود با کد پیامکی لازم است.",
            "title": "فقط برای شناخت؛ مثلاً «سرگروه شیمی» یا «مسئول گواهی». دسترسی را تیک‌های زیر تعیین می‌کنند.",
            "role": "مدیر سایت به همه‌چیز دسترسی دارد؛ همکار پنل فقط به بخش‌هایی که تیک می‌زنید.",
            "can_publish": "اگر روشن باشد، محتوای خودش را بدون تأیید مدیر منتشر می‌کند. اگر خاموش باشد، فقط پیش‌نویس می‌سازد و مدیر منتشر می‌کند.",
        }

    def __init__(self, *args, acting_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.acting_user = acting_user
        roles = [(r.value, r.label) for r in ASSIGNABLE_ROLES]
        if self.instance.pk and self.instance.role == Role.VIEWER:
            roles.append((Role.VIEWER.value, Role.VIEWER.label))  # حساب قدیمی فقط‌ورود
        self.fields["role"].choices = roles
        self.fields["role"].widget = forms.RadioSelect(choices=roles)
        self.fields["role"].initial = self.instance.role if self.instance.pk else Role.STAFF
        self.fields["module_perms"].choices = [(m.key, m.permission_label) for m in assignable_modules()]
        self.fields["is_active"].label = "حساب فعال است"
        self.fields["first_name"].label = "نام"
        self.fields["last_name"].label = "نام خانوادگی"
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["can_publish"].label = "انتشار مستقیم (بدون تأیید مدیر)"
        if self.instance.pk:
            del self.fields["invite"]  # دعوت فقط هنگام ساخت؛ برای کاربر موجود «ساخت لینک بازنشانی» هست
            if not (self.instance.has_usable_password() and self.instance.phone):
                del self.fields["clear_password"]
        else:
            del self.fields["clear_password"]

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

    def clean_module_perms(self):
        valid = {m.key for m in assignable_modules()}
        return [k for k in self.cleaned_data.get("module_perms", []) if k in valid]

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        p1, p2 = cleaned.get("password1", ""), cleaned.get("password2", "")
        invite = bool(cleaned.get("invite"))
        clear = bool(cleaned.get("clear_password"))
        phone = cleaned.get("phone") or self.instance.phone
        inst = self.instance

        # ── دسترسی‌ها ──
        if role == Role.STAFF and not cleaned.get("module_perms"):
            self.add_error("module_perms", "برای همکار پنل حداقل یک بخش را تیک بزنید.")
        if role == Role.ADMIN:  # مدیر همه‌چیز دارد؛ تیک‌ها بی‌معنی‌اند
            cleaned["module_perms"] = []
            cleaned["can_publish"] = False

        # ── ورود ──
        if invite and (p1 or p2):
            self.add_error("invite", "یا گذرواژه بنویسید یا گزینهٔ «کاربر خودش تعیین کند» را بزنید، نه هر دو.")
            return cleaned
        if clear and (p1 or p2):
            self.add_error("clear_password", "یا گذرواژهٔ تازه بنویسید یا حذفش کنید، نه هر دو.")
            return cleaned
        if clear and role == Role.ADMIN:
            self.add_error("clear_password", "مدیر سایت باید گذرواژه داشته باشد.")
        if p1 or p2:
            if p1 != p2:
                self.add_error("password2", "دو گذرواژه یکسان نیستند.")
            else:
                try:
                    password_validation.validate_password(p1, inst)
                except forms.ValidationError as e:
                    self.add_error("password1", e)

        will_have_password = bool(p1) or (bool(inst.pk) and inst.has_usable_password() and not clear)
        if not will_have_password and not invite:
            if role == Role.ADMIN:
                self.add_error("password1", "برای مدیر سایت گذرواژه بنویسید (یا گزینهٔ «کاربر خودش تعیین کند» را بزنید).")
            elif not phone:
                msg = ("بدون گذرواژه، کاربر فقط با پیامک وارد می‌شود؛ شمارهٔ همراه را بنویسید."
                       if not inst.pk else "بدون گذرواژه، شمارهٔ همراه لازم است تا کاربر با پیامک وارد شود.")
                self.add_error("phone", msg)
                if not inst.pk:
                    self.add_error("password1", "گذرواژه بنویسید، یا شمارهٔ همراه بدهید تا با پیامک وارد شود.")
        return cleaned

    @property
    def sms_only(self):
        """پس از ذخیره، این کاربر فقط با پیامک وارد می‌شود؟ (برای پیام تأیید)"""
        c = getattr(self, "cleaned_data", {})
        if c.get("password1") or c.get("invite"):
            return False
        inst = self.instance
        if inst.pk:
            return c.get("clear_password") or not inst.has_usable_password()
        return True

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get("password1"):
            user.set_password(self.cleaned_data["password1"])
        elif not user.pk and (self.cleaned_data.get("invite") or not self.cleaned_data.get("password1")):
            user.set_unusable_password()  # دعوت، یا ورود فقط با پیامک
        elif self.cleaned_data.get("clear_password"):
            user.set_unusable_password()
        if commit:
            user.save()
            self.save_m2m()
        return user
