from django.conf import settings
from django.http import Http404
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.generic import FormView, TemplateView

from apps.core.ratelimit import ratelimit

from .forms import ContactForm
from .services import create_message


@method_decorator(ratelimit("contact", 5, 3600), name="dispatch")  # ۵ پیام در ساعت برای هر آی‌پی
class ContactView(FormView):
    template_name = "contact/form.html"
    form_class = ContactForm
    success_url = reverse_lazy("contact:thanks")

    def dispatch(self, request, *args, **kwargs):
        if not settings.SITE_CONFIG["features"].get("contact_form"):
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        create_message(form, self.request)
        return super().form_valid(form)  # PRG: جلوی ثبت تکراری با Refresh

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["seo"] = {"title": "ارتباط با ما", "description": "", "robots": "noindex, follow", "canonical": "", "image": "", "og_type": "website"}
        return ctx


class ThanksView(TemplateView):
    template_name = "contact/thanks.html"
