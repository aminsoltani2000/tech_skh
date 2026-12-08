"""صفحهٔ «پیامک (sms.ir)» در داشبورد: تنظیمات، اعتبار و پیامک آزمایشی؛ فقط مدیر."""
import logging

from django.contrib import messages
from django.core.cache import cache
from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.generic import TemplateView

from apps.core.ratelimit import ratelimit
from apps.dashboard import activity
from apps.dashboard.views import AdminOnlyMixin

from . import client, services
from .forms import SmsSettingsForm, TestSendForm
from .models import SmsSettings

logger = logging.getLogger(__name__)


@method_decorator(never_cache, name="dispatch")
@method_decorator(sensitive_post_parameters("api_key"), name="post")
class SmsSettingsView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/sms_settings.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        cfg = kwargs.get("cfg") or SmsSettings.load()
        ctx["cfg"] = cfg
        ctx["form"] = kwargs.get("form") or SmsSettingsForm(instance=cfg)
        ctx["test_form"] = kwargs.get("test_form") or TestSendForm()
        ctx["credit"] = services.credit_info(cfg) if cfg.effective_api_key else None
        return ctx

    def post(self, request, *args, **kwargs):
        cfg = SmsSettings.load()
        action = request.POST.get("action", "save")

        if action == "refresh":
            services.credit_info(cfg, force=True)
            return redirect("dashboard:sms_settings")

        if action == "test":
            return self._test_send(request, cfg)

        form = SmsSettingsForm(request.POST, instance=cfg)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form, cfg=cfg))
        form.save()
        cache.delete(services.CREDIT_KEY)
        activity.log(request.user, activity.A.UPDATE, module="sms", label="تنظیمات پیامک", detail="ذخیره شد (مقدار کلید ثبت نمی‌شود)")
        messages.success(request, "تنظیمات پیامک ذخیره شد.")
        return redirect("dashboard:sms_settings")

    @method_decorator(ratelimit("sms_test", 5, 600))
    def _test_send(self, request, cfg):
        form = TestSendForm(request.POST)
        if not cfg.is_configured:
            messages.error(request, "ابتدا کلید API و شمارهٔ قالب را ذخیره کنید.")
        elif not form.is_valid():
            return self.render_to_response(self.get_context_data(test_form=form, cfg=cfg))
        else:
            try:
                client.send_verify(cfg.effective_api_key, form.cleaned_data["phone"], cfg.template_id, cfg.code_param, "123456")
                messages.success(request, "پیامک آزمایشی (کد ۱۲۳۴۵۶) به sms.ir سپرده شد؛ رسیدنش را روی گوشی بررسی کنید.")
            except client.SmsIrError as exc:
                messages.error(request, f"ارسال ناموفق: {exc}")
        return redirect("dashboard:sms_settings")
