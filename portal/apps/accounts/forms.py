from django.contrib.auth.forms import UserCreationForm

from .models import Role, User


class RegisterForm(UserCreationForm):
    """
    ثبت‌نام عمومی؛ نقش همیشه «بیننده» است و از ورودی کاربر خوانده نمی‌شود (ضد Mass-Assignment).

    شمارهٔ همراه عمداً در این فرم نیست: تأییدنشده بود، پس کسی می‌توانست شمارهٔ دیگری را اشغال کند
    (ورود پیامکی آن شماره به حساب اشغال‌کننده می‌رفت و صاحب واقعی نمی‌توانست ثبت‌نام کند) و پیام
    «شماره تکراری است» وجود شماره‌ها را فاش می‌کرد. شمارهٔ ورود پیامکی را مدیر در داشبورد ثبت می‌کند.
    """

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = Role.VIEWER
        user.is_staff = user.is_superuser = False
        if commit:
            user.save()
        return user
