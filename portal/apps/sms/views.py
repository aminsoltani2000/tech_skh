"""ورود با کد پیامکی: ۱) شمارهٔ همراه  ۲) کد تأیید (+ ارسال مجدد با شمارش معکوس)."""
from django.contrib.auth import login
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.decorators.cache import never_cache

from apps.core.ratelimit import ratelimit
from apps.dashboard import activity

from . import services
from .forms import CodeForm, PhoneForm

S_PHONE = "sms_login_phone"
S_NEXT = "sms_login_next"
S_NOTICE = "sms_login_notice"  # (سطح، متن) برای یک‌بار نمایش در صفحهٔ کد


def _safe_next(request, value):
    if value and url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return value
    return ""


def _notice(request, level, text):
    request.session[S_NOTICE] = [level, text]


def _status_notice(request, status, remaining=0):
    """پیام یکسان برای همهٔ شماره‌ها (کاربر ثبت‌شده یا نه)."""
    if status == "sent":
        _notice(request, "success", "کد تازه ارسال شد.")
    elif status == "cooldown":
        _notice(request, "info", "کد قبلی هنوز معتبر است؛ می‌توانید همان را وارد کنید.")
    elif status == "limited":
        _notice(request, "error", "سقف درخواست کد برای این شماره تمام شد. اگر کدی دارید وارد کنید، وگرنه یک ساعت بعد تلاش کنید.")
    elif status == "error":
        _notice(request, "error", "ارسال پیامک با مشکل روبه‌رو شد. چند دقیقه بعد دوباره تلاش کنید یا با گذرواژه وارد شوید.")
    else:
        _notice(request, "error", "ورود با پیامک در حال حاضر فعال نیست.")


class _SmsLoginBase(View):
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("core:home")
        if not services.sms_login_enabled():
            raise Http404
        return super().dispatch(request, *args, **kwargs)


@method_decorator(never_cache, name="dispatch")
@method_decorator(ratelimit("sms_send", 10, 600), name="dispatch")  # ۱۰ درخواست در ۱۰ دقیقه برای هر آی‌پی
class SmsLoginRequestView(_SmsLoginBase):
    template_name = "accounts/sms_login.html"

    def get(self, request):
        nxt = _safe_next(request, request.GET.get("next", ""))
        if nxt:
            request.session[S_NEXT] = nxt
        return render(request, self.template_name, {"form": PhoneForm(initial={"phone": request.session.get(S_PHONE, "")})})

    def post(self, request):
        form = PhoneForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        phone = form.cleaned_data["phone"]
        status = services.request_code(phone)
        if status == "disabled":
            form.add_error(None, "ورود با پیامک در حال حاضر فعال نیست.")
            return render(request, self.template_name, {"form": form})
        if status == "error":
            form.add_error(None, "ارسال پیامک با مشکل روبه‌رو شد. چند دقیقه بعد دوباره تلاش کنید یا با گذرواژه وارد شوید.")
            return render(request, self.template_name, {"form": form})
        # «sent» / «cooldown» / «limited»: همیشه به صفحهٔ کد می‌رود تا کدی که کاربر از قبل دارد قابل‌وارد‌کردن بماند
        request.session[S_PHONE] = phone
        _status_notice(request, status)
        return redirect("accounts:sms_verify")


@method_decorator(never_cache, name="dispatch")
@method_decorator(ratelimit("sms_verify", 15, 600), name="dispatch")
class SmsLoginVerifyView(_SmsLoginBase):
    template_name = "accounts/sms_verify.html"

    def _ctx(self, request, form):
        phone = request.session.get(S_PHONE, "")
        notice = request.session.pop(S_NOTICE, None)
        return {
            "form": form,
            "masked": services.mask_phone(phone),
            "ttl_minutes": services.CODE_TTL // 60,
            "code_length": services.CODE_LENGTH,
            "remaining": services.cooldown_remaining(phone),  # شمارش معکوس دکمهٔ «ارسال مجدد» (سمت سرور محاسبه می‌شود)
            "notice": notice,
        }

    def get(self, request):
        if not request.session.get(S_PHONE):
            return redirect("accounts:sms_login")
        return render(request, self.template_name, self._ctx(request, CodeForm()))

    def post(self, request):
        phone = request.session.get(S_PHONE)
        if not phone:
            return redirect("accounts:sms_login")
        form = CodeForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, self._ctx(request, form))

        user, reason = services.verify_code(phone, form.cleaned_data["code"])
        if user is None:
            activity.log(None, activity.A.LOGIN_FAILED, label=services.mask_phone(phone), detail="کد پیامکی نادرست یا منقضی")
            if reason == "locked":
                # نشست حفظ می‌شود تا کاربر بتواند بعد از پایان شمارش معکوس همین‌جا «ارسال مجدد» بزند
                form.add_error(None, "تعداد تلاش‌های نادرست برای این کد تمام شد. کد تازه بگیرید.")
            else:
                form.add_error(None, "کد نادرست یا منقضی شده است. دوباره امتحان کنید.")
            return render(request, self.template_name, self._ctx(request, form))

        nxt = _safe_next(request, request.session.get(S_NEXT, ""))
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")  # کلید نشست را عوض می‌کند
        request.session.pop(S_PHONE, None)
        request.session.pop(S_NEXT, None)
        if nxt:
            return redirect(nxt)
        return redirect(reverse("dashboard:home") if user.has_dashboard_access else "core:home")


@method_decorator(never_cache, name="dispatch")
@method_decorator(ratelimit("sms_resend", 10, 600), name="dispatch")
class SmsLoginResendView(_SmsLoginBase):
    """ارسال مجدد: فقط POST و فقط برای شمارهٔ داخل نشست؛ فاصلهٔ ۶۰ ثانیه در سرور اجرا می‌شود (نه فقط در مرورگر)."""

    http_method_names = ["post", "options"]

    def post(self, request):
        phone = request.session.get(S_PHONE)
        if not phone:
            return redirect("accounts:sms_login")
        status = services.request_code(phone)
        if status == "cooldown":
            _notice(request, "info", "هنوز زود است؛ پس از پایان شمارش معکوس می‌توانید دوباره درخواست دهید.")
        else:
            _status_notice(request, status)
        return redirect("accounts:sms_verify")
