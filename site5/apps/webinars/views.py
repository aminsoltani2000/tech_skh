from django.utils import timezone
from django.utils.decorators import method_decorator

from apps.core.cache import public_cache
from apps.core.forms import UNIT_LOOKUPS
from apps.core.views.public import PublicDetailView, PublicListView
from django.db.models import Q

from .forms import WebinarFilterForm
from .models import WebinarParticipant, WebinarPhase
from .selectors import public_webinar_list, related_webinars, webinar_detail_queryset


@method_decorator(public_cache(120), name="dispatch")
class WebinarListView(PublicListView):
    page_title = "وبینارها"
    pagination_key = "webinars"
    filter_form_class = WebinarFilterForm
    filter_lookups = {**UNIT_LOOKUPS, "stage": "stages", "level": "execution_level"}
    search_fields = ("title", "summary")
    sort_options = {"newest": ("-starts_at", "-id"), "oldest": ("starts_at", "id")}
    sort_labels = {"newest": "جدیدترین", "oldest": "قدیمی‌ترین"}
    card_template = "webinars/_card.html"

    def get_base_queryset(self):
        return public_webinar_list(self.request.user)

    def apply_custom_filters(self, qs, values):
        phase = values.pop("phase", None)
        if phase == WebinarPhase.UPCOMING:
            qs = qs.upcoming().order_by()
        elif phase == WebinarPhase.LIVE:
            qs = qs.live()
        elif phase == WebinarPhase.FINISHED:
            qs = qs.finished().order_by()
        elif phase == WebinarPhase.CANCELED:
            qs = qs.canceled()
        return qs, values

    def search_extra(self, term):
        # جستجوی نام مدرس/مجری بدون join تکراری (subquery)
        ids = WebinarParticipant.objects.filter(
            Q(person__first_name__icontains=term) | Q(person__last_name__icontains=term)
        ).values("webinar_id")
        return Q(pk__in=ids)


class WebinarDetailView(PublicDetailView):
    template_name = "webinars/detail.html"

    def get_queryset(self):
        return webinar_detail_queryset(self.request.user)

    def get_related(self, obj):
        user = self.request.user
        # لینک ورود فقط برای کاربر واردشده و از ۳۰ دقیقه قبل تا پایان جلسه
        now = timezone.now()
        show_join = bool(
            user.is_authenticated and obj.join_url and not obj.is_canceled
            and (obj.starts_at - now).total_seconds() <= 1800 and now <= obj.ends_at
        )
        return {"related_items": list(related_webinars(obj, user)), "show_join_link": show_join}
