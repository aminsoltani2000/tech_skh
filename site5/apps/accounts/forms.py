from django.contrib.auth.forms import UserCreationForm

from .models import Role, User


class RegisterForm(UserCreationForm):
    """ثبت‌نام عمومی؛ نقش همیشه «بیننده» است و از ورودی کاربر خوانده نمی‌شود (ضد Mass-Assignment)."""

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "phone")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = Role.VIEWER
        user.is_staff = user.is_superuser = False
        if commit:
            user.save()
        return user
