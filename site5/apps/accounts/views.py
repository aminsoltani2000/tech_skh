from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.views import LoginView, PasswordResetCompleteView, PasswordResetConfirmView
from django.http import Http404
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views.generic import CreateView

from apps.core.ratelimit import ratelimit

from .forms import RegisterForm


@method_decorator(ratelimit("login", 10, 600), name="dispatch")  # ۱۰ تلاش در ۱۰ دقیقه برای هر آی‌پی
class SiteLoginView(LoginView):
    """ورود با نام کاربری و گذرواژه. مدیر/نویسنده بدون «next» مستقیم به داشبورد می‌رود، بیننده به صفحهٔ اصلی."""

    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        from apps.sms.services import sms_login_enabled

        ctx = super().get_context_data(**kwargs)
        ctx["sms_login_enabled"] = sms_login_enabled()
        return ctx

    def get_default_redirect_url(self):
        user = self.request.user
        if user.is_authenticated and getattr(user, "has_dashboard_access", False):
            return reverse("dashboard:home")
        return super().get_default_redirect_url()


@method_decorator(ratelimit("register", 5, 3600), name="dispatch")
class RegisterView(CreateView):
    form_class = RegisterForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("core:home")

    def dispatch(self, request, *args, **kwargs):
        if not settings.SITE_CONFIG["features"].get("user_registration"):
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        return response


@method_decorator(ratelimit("pwreset", 20, 600), name="dispatch")  # جلوگیری از حدس زدن توکن
class SitePasswordSetView(PasswordResetConfirmView):
    """تعیین گذرواژه با لینکی که مدیر ساخته (دعوت کاربر جدید یا بازیابی گذرواژه). بعد از موفقیت وارد نمی‌شود؛ باید با گذرواژهٔ تازه وارد شود."""

    template_name = "accounts/password_set.html"
    success_url = reverse_lazy("accounts:password_reset_complete")
    post_reset_login = False

    def form_valid(self, form):
        response = super().form_valid(form)
        from apps.dashboard import activity

        activity.log(form.user, activity.A.PASSWORD, form.user, module="کاربران", detail="گذرواژه را با لینک مدیر تعیین کرد")
        return response


class SitePasswordSetDoneView(PasswordResetCompleteView):
    template_name = "accounts/password_set_done.html"
