import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, ProtectedError, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve, reverse
from django.utils.decorators import method_decorator
from django.utils.encoding import force_bytes
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_encode
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.generic import ListView, TemplateView

from apps.core import permissions as perms
from apps.core.models import PublishStatus
from apps.core import trash
from apps.core.services import save_with_formsets, set_status, soft_delete

from . import activity, stats
from .formsets import shared
from .forms import UserForm
from .registry import REGISTRY

logger = logging.getLogger(__name__)


class DashboardAccessMixin(LoginRequiredMixin):
    """ورود + نقش داشبورد. کاربر ناشناس → صفحهٔ ورود؛ کاربر واردشدهٔ بدون دسترسی → ۴۰۳."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not perms.has_dashboard_access(request.user):
            raise PermissionDenied
        return View.dispatch(self, request, *args, **kwargs)

    def nav_modules(self):
        return [m for m in REGISTRY.values() if perms.can_access_module(self.request.user, m)]

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["nav_modules"] = self.nav_modules()
        ctx["is_admin"] = perms.is_admin(self.request.user)
        if ctx["is_admin"]:
            from apps.contact.models import ContactMessage, MessageStatus

            ctx["unread_messages"] = ContactMessage.objects.filter(status=MessageStatus.NEW).count()
            ctx["trash_count"] = stats.trash_count()
            ctx["django_admin_url"] = "/" + settings.ADMIN_URL.lstrip("/")
        return ctx


class ModuleMixin(DashboardAccessMixin):
    module = None  # با as_view(module=...) تزریق می‌شود

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and perms.has_dashboard_access(request.user):
            if not perms.can_access_module(request.user, self.module):
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def scoped_queryset(self):
        return perms.editable_queryset(self.request.user, self.module)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["module"] = self.module
        return ctx


# ───────────────────────── خانه ─────────────────────────
class DashboardHomeView(DashboardAccessMixin, TemplateView):
    template_name = "dashboard/home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        cards = stats.module_cards(user)
        ctx["cards"] = cards
        ctx["totals"] = {
            "all": sum(c["total"] for c in cards), "published": sum(c["published"] for c in cards),
            "draft": sum(c["draft"] for c in cards), "review": sum(c["review"] for c in cards),
        }
        ctx["recent"] = stats.recent_items(user, 8)
        if ctx["is_admin"]:
            ov = stats.admin_overview(user)
            ctx.update(summary=ov["summary"], top_content=ov["top_content"], content_views_total=ov["content_views_total"],
                       chart=stats.line_chart(ov["series"], [("views", "بازدید صفحه"), ("visitors", "بازدیدکنندهٔ یکتا")]),
                       system=stats.live_stats(),
                       attention=cache.get_or_set("dash:attention", lambda: stats.attention_items(user), 60),
                       activity_feed=stats.recent_activity(8))
            from apps.sms.models import SmsSettings
            from apps.sms.services import credit_info

            sms_cfg = SmsSettings.load()
            if sms_cfg.effective_api_key:
                ctx["sms_credit"] = credit_info(sms_cfg, timeout=3)  # کش ۶۰ ثانیه؛ خطا ۳۰ ثانیه
        else:
            ctx["top_content"] = stats.top_content(user, 5)
        return ctx


# ───────────────────────── آمار و ترافیک (فقط مدیر) ─────────────────────────
class AdminOnlyMixin(DashboardAccessMixin):
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not perms.is_admin(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class AnalyticsView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/analytics.html"
    RANGES = (7, 30, 90)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        try:
            days = int(self.request.GET.get("days", 30))
        except ValueError:
            days = 30
        days = days if days in self.RANGES else 30
        series = stats.traffic_series(days)
        ctx.update(
            days=days, ranges=self.RANGES, summary=stats.traffic_summary(series),
            chart=stats.line_chart(series, [("views", "بازدید صفحه"), ("visitors", "بازدیدکنندهٔ یکتا")]),
            content_chart=stats.line_chart(series, [("content_views", "بازدید محتوا")], height=200),
            pages=stats.top_pages(days), trending=stats.trending_content(days),
            alltime=stats.top_content(self.request.user, 8), by_module=stats.views_by_module(),
        )
        return ctx


class SystemView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/system.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["sys"] = stats.system_info()
        return ctx


class SystemStatsJsonView(AdminOnlyMixin, View):
    """JSON سبک برای به‌روزرسانی زندهٔ نشانگرهای سرور (هر چند ثانیه)."""

    @method_decorator(never_cache)
    def get(self, request):
        return JsonResponse(stats.live_stats())


# ───────────────────────── فهرست ─────────────────────────
def _model_has(model, name):
    return any(f.name == name for f in model._meta.get_fields())


class ModuleListView(ModuleMixin, ListView):
    template_name = "dashboard/list.html"
    context_object_name = "rows"

    def sort_options(self):
        m = self.module.model
        opts = {"-updated_at": "آخرین ویرایش", "-published_at": "تاریخ انتشار", "-created_at": "تاریخ ایجاد"}
        if _model_has(m, "view_count"):
            opts["-view_count"] = "بیشترین بازدید"
        if _model_has(m, "title"):
            opts["title"] = "عنوان (الفبا)"
        return opts

    def current_sort(self):
        sort = self.request.GET.get("sort", "")
        return sort if sort in self.sort_options() else "-updated_at"

    def get_paginate_by(self, queryset):
        from django.conf import settings

        return settings.SITE_CONFIG["pagination"]["dashboard"]

    def get_queryset(self):
        qs = self.scoped_queryset().select_related("created_by", *self.module.select_related)
        status = self.request.GET.get("status", "")
        if status in PublishStatus.values:
            qs = qs.filter(status=status)
        q = self.request.GET.get("q", "").strip()[:100]
        if q and self.module.search_fields:
            cond = Q()
            for f in self.module.search_fields:
                cond |= Q(**{f"{f}__icontains": q})
            qs = qs.filter(cond)
        creator = self.current_creator()
        if creator:
            qs = qs.filter(created_by_id=creator)
        return qs.order_by(self.current_sort(), "-id")

    def current_creator(self):
        """فیلتر «ثبت‌کننده» فقط برای مدیر (نویسنده‌ها همین‌طور فقط محتوای خودشان را می‌بینند)."""
        raw = self.request.GET.get("creator", "")
        return int(raw) if perms.is_admin(self.request.user) and raw.isdigit() else None

    def creators(self):
        if not perms.is_admin(self.request.user):
            return []
        from apps.accounts.models import User

        ids = self.module.model._default_manager.exclude(created_by__isnull=True).order_by().values_list("created_by_id", flat=True).distinct()
        return [(u.pk, str(u)) for u in User.objects.filter(pk__in=list(ids)[:200]).order_by("username")]

    def paginate_queryset(self, queryset, page_size):
        paginator = self.get_paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get("page"))
        return paginator, page, page.object_list, page.has_other_pages()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        model = self.module.model
        rows = []
        for o in ctx["page_obj"]:
            live = getattr(o, "is_live", False) and hasattr(o, "get_absolute_url")
            rows.append({
                "obj": o, "can_edit": perms.can_edit(user, self.module, o), "can_delete": perms.can_delete(user, self.module, o),
                "public_url": o.get_absolute_url() if live else "",
                "can_preview": hasattr(o, "get_absolute_url") and not live,
            })
        counts = dict(self.scoped_queryset().order_by().values_list("status").annotate(n=Count("pk", distinct=True)))
        ctx.update(
            rows=rows, can_create=perms.can_create(user, self.module), statuses=PublishStatus.choices,
            current_status=self.request.GET.get("status", ""), q=self.request.GET.get("q", ""),
            status_counts=counts, total_count=sum(counts.values()),
            has_views=_model_has(model, "view_count"), has_cover=_model_has(model, "cover_image"),
            has_title=_model_has(model, "title"), has_flags=_model_has(model, "is_featured"),
            sorts=self.sort_options(), current_sort=self.current_sort(),
            can_bulk=perms.can_change_status(user) or any(r["can_delete"] or r["can_edit"] for r in rows),
            creators=self.creators(), current_creator=self.current_creator(),
        )
        return ctx


# ───────────────────────── عملیات گروهی ─────────────────────────
class ModuleBulkView(ModuleMixin, View):
    """
    انتشار/بایگانی/پیش‌نویس (فقط مدیر)، «ارسال برای تأیید» (هر کس برای موارد قابل‌ویرایشِ خودش) و
    حذف گروهی (هر کس هر رکوردی که خودش مجاز به حذفش است). نتیجه همیشه با پیام فارسی روشن گزارش می‌شود.
    """

    http_method_names = ["post"]

    def post(self, request):
        action = request.POST.get("action", "")
        ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()][:200]
        back = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(back, {request.get_host()}, require_https=request.is_secure()):
            back = reverse(f"dashboard:{self.module.url_name}_list")
        if not ids:
            messages.warning(request, "هیچ موردی انتخاب نشده بود؛ ابتدا تیک موردهای دلخواه را بزنید.")
            return redirect(back)
        objs = list(self.scoped_queryset().filter(pk__in=ids))
        done = 0
        if action in ACTIONS:
            if not perms.can_change_status(request.user):
                raise PermissionDenied
            for obj in objs:
                if obj.status == ACTIONS[action]:
                    continue
                set_status(obj, request.user, ACTIONS[action])
                activity.log(request.user, activity.A.STATUS, obj, module=self.module.title,
                             detail=f"{obj.get_status_display()} (عملیات گروهی)")
                done += 1
            skipped = len(objs) - done
            word = {"publish": "منتشر", "archive": "بایگانی", "draft": "به پیش‌نویس برگردانده"}[action]
            if done:
                messages.success(request, f"{done} مورد {word} شد." + (f" ({skipped} مورد از قبل در همین وضعیت بود.)" if skipped else ""))
            else:
                messages.info(request, "همهٔ موردهای انتخاب‌شده از قبل در همین وضعیت بودند؛ تغییری لازم نبود.")
        elif action == "review":
            for obj in objs:
                if obj.status == PublishStatus.DRAFT and perms.can_edit(request.user, self.module, obj):
                    set_status(obj, request.user, PublishStatus.REVIEW)
                    activity.log(request.user, activity.A.STATUS, obj, module=self.module.title,
                                 detail="ارسال برای تأیید (عملیات گروهی)")
                    done += 1
            if done:
                messages.success(request, f"{done} مورد برای تأیید مدیر ارسال شد.")
            else:
                messages.warning(request, "فقط «پیش‌نویس»هایی که اجازهٔ ویرایششان را دارید به تأیید ارسال می‌شوند؛ موردی پیدا نشد.")
        elif action == "delete":
            for obj in objs:
                if perms.can_delete(request.user, self.module, obj):
                    soft_delete(obj, request.user)
                    activity.log(request.user, activity.A.DELETE, obj, module=self.module.title, detail="حذف گروهی")
                    done += 1
            stats.bump_trash()
            if done:
                messages.success(request, f"{done} مورد به سطل زباله رفت؛ مدیر می‌تواند آن را بازیابی کند."
                                 + (f" ({len(objs) - done} مورد اجازهٔ حذف نداشت.)" if done < len(objs) else ""))
            else:
                messages.error(request, "هیچ‌کدام از موردهای انتخاب‌شده را اجازهٔ حذفش ندارید.")
        else:
            raise Http404
        return redirect(back)


# ───────────────────────── ایجاد / ویرایش ─────────────────────────
class ModuleFormView(ModuleMixin, TemplateView):
    template_name = "dashboard/form.html"
    obj = None
    is_new = True

    def get_form_class(self):
        m, user = self.module, self.request.user
        if not perms.is_admin(user) and m.limited_form_class:
            return m.limited_form_class
        return m.form_class

    def get_formset_defs(self):
        m = self.module
        if not perms.is_admin(self.request.user) and m.limited_formsets is not None:
            return m.limited_formsets
        return m.formsets

    def build(self, data=None, files=None):
        instance = self.obj or self.module.model()
        form = self.get_form_class()(data, files, instance=instance, user=self.request.user)
        for name, text in self.FIELD_HELP.items():
            if name in form.fields and not form.fields[name].help_text:
                form.fields[name].help_text = text
        formsets = {
            name: shared(cls)(data, files, instance=instance, prefix=name) for name, cls in self.get_formset_defs()
        }
        return form, formsets

    def get_object(self):
        return None

    def check_permission(self):
        pass

    def get(self, request, *args, **kwargs):
        self.obj = self.get_object()
        self.check_permission()
        form, formsets = self.build()
        return self.render(form, formsets)

    def post(self, request, *args, **kwargs):
        self.obj = self.get_object()
        self.check_permission()
        form, formsets = self.build(request.POST, request.FILES)
        valid = form.is_valid()
        valid = all([fs.is_valid() for fs in formsets.values()]) and valid
        if valid and self.module.extra_validation:
            try:
                self.module.extra_validation(form, formsets)
            except ValidationError as e:
                form.add_error(None, e)
                valid = False
        if valid:
            summary = "" if self.is_new else activity.changes(form, formsets.values())
            try:
                obj = save_with_formsets(user=request.user, form=form, formsets=list(formsets.values()))
            except Exception:  # noqa: BLE001
                logger.exception("dashboard save failed: %s", self.module.key)
                activity.log(request.user, activity.A.ERROR, label=str(self.obj or ""), module=self.module.title,
                             detail="ذخیره‌سازی ناموفق بود", object_id=getattr(self.obj, "pk", None))
                form.add_error(None, "ذخیره‌سازی ناموفق بود و چیزی تغییر نکرد. دوباره تلاش کنید؛ اگر تکرار شد، "
                                     "زمان و کاری که انجام می‌دادید را به مدیر سامانه اطلاع دهید.")
            else:
                activity.log(request.user, activity.A.UPDATE if not self.is_new else activity.A.CREATE, obj,
                             module=self.module.title, detail=summary)
                verb = "ایجاد و ذخیره" if self.is_new else "ذخیره"
                messages.success(request, f"«{obj}» در «{self.module.title}» {verb} شد.")
                if "_continue" in request.POST:
                    target = reverse(f"dashboard:{self.module.url_name}_edit", args=[obj.pk])
                else:
                    target = reverse(f"dashboard:{self.module.url_name}_list")
                if request.headers.get("x-requested-with") == "XMLHttpRequest":  # آپلود با نوار پیشرفت
                    return JsonResponse({"ok": True, "redirect": target})
                return redirect(target)
        return self.render(form, formsets, status=400)

    # گروه‌بندی فیلدها: ستون کناری (انتشار، تصویر، دسته‌بندی، سئو)؛ بقیه در ستون اصلی به ترتیب فرم.
    SIDE_GROUPS = (
        ("انتشار", ("status", "visibility", "published_at", "is_pinned", "is_featured")),
        ("تصویر شاخص", ("cover_image", "cover_alt")),
        ("دسته‌بندی و ارتباط‌ها", ("category", "priority", "author", "author_new", "tags", "tags_new", "stages",
                                    "organizations", "groups")),
        ("نشانی و سئو", ("slug", "meta_title", "meta_description")),
    )

    # گروه‌هایی که پیش‌فرض بسته‌اند (تنظیمات پیشرفته)؛ اگر خطایی در آن‌ها باشد خودکار باز می‌شوند
    COLLAPSED_GROUPS = {"نشانی و سئو"}

    # راهنمای کوتاه کنار فیلدهای مهم (فقط وقتی خودِ فرم راهنمایی نگذاشته باشد)
    FIELD_HELP = {
        "title": "عنوانی کوتاه و گویا؛ همین عنوان در فهرست و نتایج جستجو دیده می‌شود.",
        "subtitle": "اختیاری؛ زیر عنوان اصلی نمایش داده می‌شود.",
        "summary": "یکی دو جمله برای کارت‌های فهرست و پیش‌نمایش در شبکه‌های اجتماعی.",
        "status": "«پیش‌نویس» فقط برای شماست؛ برای انتشار، مدیر آن را تأیید می‌کند.",
        "visibility": "چه کسانی می‌توانند این مورد را ببینند.",
        "published_at": "اگر تاریخ آینده بگذارید در همان زمان خودکار نمایش داده می‌شود.",
        "cover_image": "تصویر افقی (حداکثر ۵ مگابایت؛ jpg، png یا webp).",
        "cover_alt": "توضیح کوتاه تصویر برای نابینایان و موتورهای جستجو.",
        "slug": "نشانی انگلیسی صفحه (مثلاً ai-in-education). خالی بگذارید تا خودکار ساخته شود.",
        "meta_title": "اختیاری؛ عنوان مخصوص موتورهای جستجو. خالی = همان عنوان.",
        "meta_description": "اختیاری؛ توضیح ۱۴۰ تا ۱۶۰ حرفی برای نتایج جستجو.",
        "is_pinned": "مورد سنجاق‌شده بالای فهرست می‌ماند.",
        "is_featured": "در بخش «ویژه»ی صفحهٔ اصلی نمایش داده می‌شود.",
        "category": "دسته‌ای که این مورد در آن فهرست می‌شود.",
        "tags": "برچسب‌ها به پیدا شدن مطالب مرتبط کمک می‌کنند.",
    }

    # راهنما و برچسب دکمهٔ «افزودن» هر بخشِ ردیفی (بخش‌های بدون تعریف: بدون راهنما)
    # advanced: فیلدهایی که پیش‌فرض زیر «گزینه‌های بیشتر» جمع می‌شوند
    FORMSET_TEXTS = {
        "attachments": {"hint": "فایل، تصویر، فیلم یا لینک اضافه کنید", "add_label": "افزودن پیوست",
                        "advanced": "role,caption,is_primary,is_public,order"},
        "options": {"hint": "گزینهٔ درست را تیک بزنید", "add_label": "افزودن گزینه"},
        "participants": {
            "hint": "از فهرست انتخاب کنید یا نام و نام خانوادگیِ فرد جدید را بنویسید",
            "add_label": "افزودن مدرس / مجری",
        },
    }

    # فیلدهای اصلیِ هر بخش به‌ترتیب نمایش (بالای فرم). هرچه اینجا نباشد در «تنظیمات بیشتر» پایین فرم می‌رود؛
    # فیلد اجباریِ بدون مقدار پیش‌فرض خودکار به بالا می‌آید تا کسی از قلم نیندازدش.
    PRIMARY_FIELDS = {
        "news": ("title", "cover_image", "body", "summary"),
        "educational-content": ("title", "subtitle", "cover_image", "summary", "body", "resource_kind", "course", "course_new",
                                "course_new_stage", "grade", "study_field", "chapter_new", "topic_new"),
        "question-bank": ("title", "summary", "course", "course_new", "course_new_stage", "grade", "study_field",
                          "chapter_new", "topic_new", "academic_year_new"),
        "webinars": ("title", "cover_image", "summary", "body", "starts_at", "ends_at"),
        "teacher-resources": ("title", "cover_image", "summary", "body", "resource_type", "stages", "grades", "courses",
                              "course_new", "course_new_stage"),
        "festivals": ("title", "cover_image", "summary", "body", "festival_type", "starts_on", "submission_deadline", "ends_on"),
        "reports": ("title", "summary", "body", "category", "report_date"),
        "pages": ("title", "lead", "body"),
        "organizations": ("name", "kind", "image", "summary", "description"),
        "educational-groups": ("name", "stage", "course", "course_new", "image", "summary", "description"),
    }
    DEFAULT_PRIMARY = ("title", "name", "cover_image", "image", "summary", "lead", "body", "description")
    PUBLISH_FIELDS = ("status", "visibility", "published_at")

    def layout(self, form):
        """→ (فیلدهای اصلی، گروه‌های «تنظیمات بیشتر»، خلاصهٔ وضعیت برای سرتیتر آن)."""
        visible = {f.name: f for f in form.visible_fields()}
        wanted = self.PRIMARY_FIELDS.get(self.module.key, self.DEFAULT_PRIMARY)
        names = [n for n in wanted if n in visible]
        for n, f in visible.items():  # اجباریِ بدون مقدار پیش‌فرض (مثلاً «درس») همیشه بالا؛ اجباری‌های دارای پیش‌فرض (اولویت، وضعیت) در «بیشتر»
            has_default = form.initial.get(n) not in (None, "") or f.field.initial not in (None, "")
            if n not in names and f.field.required and not has_default and n not in self.PUBLISH_FIELDS and f.widget_type != "checkbox":
                names.append(n)
        main = [visible[n] for n in names]
        placed = {n for _t, ns in self.SIDE_GROUPS for n in ns}
        groups = []
        for title, ns in self.SIDE_GROUPS:
            fields = [visible[n] for n in ns if n in visible and n not in names]
            if title == "نشانی و سئو":  # «اطلاعات تکمیلی» (بقیهٔ فیلدهای مخصوص هر بخش) قبل از سئو
                rest = [f for n, f in visible.items() if n not in names and n not in placed]
                if rest:
                    groups.append({"title": "اطلاعات تکمیلی", "fields": rest, "has_err": any(f.errors for f in rest)})
            if fields:
                groups.append({"title": title, "fields": fields, "has_err": any(f.errors for f in fields)})
        status = []
        for key in ("status", "visibility"):
            f = form.fields.get(key)
            if f is not None and key in visible:
                val = form[key].value()
                label = dict(f.choices).get(val) or dict(f.choices).get(str(val))
                if label:
                    status.append(str(label))
        return main, groups, " · ".join(status)

    def error_summary(self, form, formsets):
        """فهرست خطاها با نام فارسی فیلد، برای نمایش بالای فرم و پرش به فیلد."""
        out = []
        for name, errs in form.errors.items():
            if name == "__all__":
                continue
            field = form.fields.get(name)
            label = str(field.label) if field is not None and field.label else name
            out.append({"label": label, "message": " ".join(errs), "anchor": f"id_{name}"})
        for fname, fs in formsets.items():
            n = sum(1 for f in fs.forms if f.errors)
            if n:
                title = str(fs.model._meta.verbose_name_plural)
                out.append({"label": title, "message": f"{n} ردیف نیاز به اصلاح دارد.", "anchor": f"fs-{fname}"})
            elif fs.non_form_errors():
                out.append({"label": str(fs.model._meta.verbose_name_plural), "message": " ".join(fs.non_form_errors()),
                            "anchor": f"fs-{fname}"})
        return out

    def render(self, form, formsets, status=200):
        media = form.media
        for fs in formsets.values():
            media += fs.media  # جاوااسکریپت/CSS ویجت‌ها (ویرایشگر، انتخابگر تاریخ) یک‌بار و بدون تکرار
        main, more, more_summary = self.layout(form)
        blocks = [
            {"name": n, "fs": fs, "title": fs.model._meta.verbose_name_plural,
             **{"hint": "", "add_label": "افزودن ردیف", "advanced": ""}, **self.FORMSET_TEXTS.get(n, {})}
            for n, fs in formsets.items()
        ]
        ctx = self.get_context_data(
            form=form, formsets=formsets, formset_blocks=blocks, main_fields=main, more_groups=more, more_summary=more_summary,
            more_open=any(g["has_err"] for g in more),
            obj=self.obj, is_new=self.is_new, media=media,
            error_list=self.error_summary(form, formsets) if (form.is_bound and status >= 400) else [],
            can_preview=bool(self.obj is not None and hasattr(self.obj, "get_absolute_url")),
            history_url=(reverse("dashboard:activity") + f"?module={self.module.title}&object_id={self.obj.pk}")
            if (self.obj is not None and perms.is_admin(self.request.user)) else "",
        )
        return render(self.request, self.template_name, ctx, status=status)


class ModuleCreateView(ModuleFormView):
    def check_permission(self):
        if not perms.can_create(self.request.user, self.module):
            raise PermissionDenied


class ModuleUpdateView(ModuleFormView):
    is_new = False

    def get_object(self):
        # فقط از میان رکوردهای مجاز کاربر؛ شناسهٔ دیگران → ۴۰۴ (ضد IDOR)
        return get_object_or_404(self.scoped_queryset(), pk=self.kwargs["pk"])

    def check_permission(self):
        if not perms.can_edit(self.request.user, self.module, self.obj):
            raise PermissionDenied


# ───────────────────────── پیش‌نمایش پیش از انتشار ─────────────────────────
class _PreviewMixin:
    """همان صفحهٔ عمومیِ مورد، بدون شرط انتشار و بدون شمارش بازدید؛ فقط برای کاربرِ دارای دسترسی به رکورد."""

    record_views = False
    preview_pk = None

    def get_queryset(self):
        from django.db.models.sql.where import WhereNode

        qs = super().get_queryset()._chain()
        qs.query.where = WhereNode()  # شرط‌های «منتشرشده/سطح دسترسی» حذف؛ select_related/prefetch حفظ می‌شود
        return qs.filter(pk=self.preview_pk)


class ModulePreviewView(ModuleMixin, View):
    http_method_names = ["get"]

    def get(self, request, pk):
        obj = get_object_or_404(self.scoped_queryset(), pk=pk)
        if not hasattr(obj, "get_absolute_url"):
            raise Http404
        try:
            match = resolve(obj.get_absolute_url())
        except Resolver404:
            raise Http404 from None
        base = getattr(match.func, "view_class", None)
        from apps.core.views.public import PublicDetailView

        if base is None or not issubclass(base, PublicDetailView):
            raise Http404
        view_cls = type("PreviewDetailView", (_PreviewMixin, base), {"preview_pk": obj.pk})
        back = reverse(f"dashboard:{self.module.url_name}_edit", args=[obj.pk])
        response = view_cls.as_view(extra_context={"is_preview": True, "preview_back": back})(request, **match.kwargs)
        if hasattr(response, "render"):
            response.render()
        response["Cache-Control"] = "no-store, private"
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response


# ───────────────────────── حذف (سطل زباله / دائمی) ─────────────────────────
class ModuleDeleteView(ModuleMixin, TemplateView):
    template_name = "dashboard/confirm_delete.html"

    def get_obj(self):
        obj = get_object_or_404(self.scoped_queryset(), pk=self.kwargs["pk"])
        if not perms.can_delete(self.request.user, self.module, obj):
            raise PermissionDenied
        return obj

    def get(self, request, *args, **kwargs):  # فقط صفحهٔ تأیید؛ GET هرگز چیزی حذف نمی‌کند
        obj = self.get_obj()
        files, size = trash.object_files_info(obj)
        return render(request, self.template_name, self.get_context_data(
            obj=obj, files_count=files, files_size=size, can_purge=perms.is_admin(request.user)))

    def post(self, request, *args, **kwargs):
        obj = self.get_obj()
        label = str(obj)
        if request.POST.get("mode") == "purge":
            if not perms.is_admin(request.user):
                raise PermissionDenied
            try:
                trash.purge_object(obj)
            except ProtectedError:
                messages.error(request, f"«{label}» حذف دائمی نشد: مورد دیگری به آن وابسته است.")
                return redirect(reverse(f"dashboard:{self.module.url_name}_delete", args=[obj.pk]))
            stats.bump_trash()
            activity.log(request.user, activity.A.PURGE, label=label, module=self.module.title, object_id=self.kwargs["pk"])
            messages.success(request, f"«{label}» برای همیشه حذف شد (همراه همهٔ فایل‌هایش).")
        else:
            soft_delete(obj, request.user)
            stats.bump_trash()
            activity.log(request.user, activity.A.DELETE, obj, module=self.module.title)
            messages.success(request, f"«{label}» به سطل زباله رفت.")
        return redirect(reverse(f"dashboard:{self.module.url_name}_list"))


# ───────────────────────── عملیات وضعیت (فقط مدیر، فقط POST) ─────────────────────────
ACTIONS = {"publish": PublishStatus.PUBLISHED, "archive": PublishStatus.ARCHIVED, "draft": PublishStatus.DRAFT}


class ModuleActionView(ModuleMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk, action):
        if not perms.can_change_status(request.user):
            raise PermissionDenied
        if action not in ACTIONS:
            raise Http404
        obj = get_object_or_404(self.scoped_queryset(), pk=pk)
        set_status(obj, request.user, ACTIONS[action])
        activity.log(request.user, activity.A.STATUS, obj, module=self.module.title, detail=obj.get_status_display())
        messages.success(request, f"وضعیت «{obj}» تغییر کرد.")
        return redirect(reverse(f"dashboard:{self.module.url_name}_list"))


# ───────────────────────── پیام‌های تماس (فقط مدیر) ─────────────────────────
class ContactListView(AdminOnlyMixin, ListView):
    template_name = "dashboard/contact_list.html"
    context_object_name = "messages_list"

    def get_paginate_by(self, queryset):
        from django.conf import settings

        return settings.SITE_CONFIG["pagination"]["dashboard"]

    def get_queryset(self):
        from apps.contact.models import ContactMessage, MessageStatus

        qs = ContactMessage.objects.select_related("handled_by").defer("message")
        status = self.request.GET.get("status", "")
        if status in MessageStatus.values:
            qs = qs.filter(status=status)
        return qs.order_by("-created_at", "-id")

    def paginate_queryset(self, queryset, page_size):
        paginator = self.get_paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get("page"))
        return paginator, page, page.object_list, page.has_other_pages()


class ContactDetailView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/contact_detail.html"

    def get_message(self):
        from apps.contact.models import ContactMessage

        return get_object_or_404(ContactMessage.objects.select_related("handled_by"), pk=self.kwargs["pk"])

    def get(self, request, *args, **kwargs):
        from apps.contact.models import MessageStatus

        msg = self.get_message()
        if msg.status == MessageStatus.NEW:  # GET فقط «خوانده شد» را علامت می‌زند، نه داده‌ی حساس
            msg.status = MessageStatus.READ
            msg.handled_by = request.user
            msg.save(update_fields=["status", "handled_by", "updated_at"])
        return render(request, self.template_name, self.get_context_data(msg=msg))

    def post(self, request, *args, **kwargs):
        from apps.contact.models import MessageStatus

        msg = self.get_message()
        status = request.POST.get("status", "")
        if status in MessageStatus.values:
            msg.status = status
            msg.internal_note = request.POST.get("internal_note", "")[:2000]
            msg.handled_by = request.user
            msg.save(update_fields=["status", "internal_note", "handled_by", "updated_at"])
            activity.log(request.user, activity.A.STATUS, msg, module="پیام‌های تماس", label=f"پیام «{msg.full_name}»",
                         detail=f"وضعیت: {msg.get_status_display()}")
            messages.success(request, "وضعیت و یادداشت پیام ذخیره شد.")
        else:
            messages.error(request, "وضعیت انتخاب‌شده معتبر نیست.")
        return redirect(reverse("dashboard:contact_detail", args=[msg.pk]))


# ───────────────────────── کاربران (فقط مدیر) ─────────────────────────
def make_access_link(request, user):
    """لینک یک‌بارمصرفِ تعیین گذرواژه (دعوت کاربر جدید یا بازیابی). ذخیره نمی‌شود؛ با تغییر گذرواژه یا ورود بی‌اعتبار می‌شود."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return request.build_absolute_uri(reverse("accounts:password_reset_confirm", args=[uid, token]))


class UserListView(AdminOnlyMixin, ListView):
    template_name = "dashboard/users_list.html"
    context_object_name = "users"

    def get_paginate_by(self, queryset):
        from django.conf import settings

        return settings.SITE_CONFIG["pagination"]["dashboard"]

    def get_queryset(self):
        from apps.accounts.models import Role, User

        qs = User.objects.all()
        role = self.request.GET.get("role", "")
        if role in Role.values:
            qs = qs.filter(role=role)
        state = self.request.GET.get("state", "")
        if state == "active":
            qs = qs.filter(is_active=True)
        elif state == "inactive":
            qs = qs.filter(is_active=False)
        q = self.request.GET.get("q", "").strip()[:100]
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                           | Q(email__icontains=q) | Q(phone__icontains=q))
        return qs.order_by("-is_active", "role", "username")

    def paginate_queryset(self, queryset, page_size):
        paginator = self.get_paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get("page"))
        return paginator, page, page.object_list, page.has_other_pages()

    def get_context_data(self, **kwargs):
        from apps.accounts.models import Role, User

        ctx = super().get_context_data(**kwargs)
        counts = dict(User.objects.order_by().values_list("role").annotate(n=Count("pk")))
        ctx.update(roles=Role.choices, current_role=self.request.GET.get("role", ""), q=self.request.GET.get("q", ""),
                   current_state=self.request.GET.get("state", ""), role_counts=counts, total_users=sum(counts.values()))
        return ctx


def _active_admin_count(exclude_pk=None):
    from apps.accounts.models import Role, User

    qs = User.objects.filter(role=Role.ADMIN, is_active=True)
    return qs.exclude(pk=exclude_pk).count() if exclude_pk else qs.count()


class UserFormView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/user_form.html"

    def get_user(self):
        from apps.accounts.models import User

        pk = self.kwargs.get("pk")
        return get_object_or_404(User, pk=pk) if pk else None

    def render(self, form, user, status=200):
        from apps.sms.services import sms_login_enabled

        ctx = self.get_context_data(form=form, edited=user, is_new=user is None, is_self=bool(user and user.pk == self.request.user.pk))
        ctx["sms_ready"] = sms_login_enabled()
        ctx["error_list"] = [
            {"label": str(form.fields[n].label), "message": " ".join(e), "anchor": f"id_{n}"}
            for n, e in form.errors.items() if n in form.fields
        ] if form.is_bound else []
        if user is not None:
            ctx["history_url"] = reverse("dashboard:activity") + f"?module=کاربران&object_id={user.pk}"
        return render(self.request, self.template_name, ctx, status=status)

    def get(self, request, *args, **kwargs):
        user = self.get_user()
        return self.render(UserForm(instance=user, acting_user=request.user), user)

    def post(self, request, *args, **kwargs):
        user = self.get_user()
        form = UserForm(request.POST, instance=user, acting_user=request.user)
        if form.is_valid():
            was_new = user is None
            summary = "" if was_new else activity.changes(form)
            invite = bool(form.cleaned_data.get("invite"))
            sms_only = bool(form.sms_only)
            try:
                saved = form.save()
            except Exception:  # noqa: BLE001
                logger.exception("user save failed")
                activity.log(request.user, activity.A.ERROR, label=str(user or form.cleaned_data.get("username", "")),
                             module="کاربران", detail="ذخیرهٔ کاربر ناموفق بود")
                form.add_error(None, "ذخیرهٔ کاربر ناموفق بود و چیزی تغییر نکرد. دوباره تلاش کنید.")
                return self.render(form, user, status=400)
            detail = ("نقش: " + saved.get_role_display()) if was_new else summary
            if was_new and saved.title:
                detail += f" · {saved.title}"
            if was_new and sms_only:
                detail += " · ورود با پیامک"
            if was_new and invite:
                detail += " · با لینک دعوت"
            activity.log(request.user, activity.A.CREATE if was_new else activity.A.UPDATE, saved, module="کاربران", detail=detail)
            if saved.pk == request.user.pk and form.cleaned_data.get("password1"):
                update_session_auth_hash(request, saved)  # با تغییر گذرواژهٔ خودتان از سامانه بیرون نمی‌افتید
            messages.success(request, f"کاربر «{saved}» {'ایجاد و ذخیره' if was_new else 'ذخیره'} شد.")
            if sms_only:
                from apps.sms.services import sms_login_enabled

                if saved.phone and sms_login_enabled():
                    messages.info(request, f"«{saved}» گذرواژه ندارد و با شمارهٔ {saved.phone} و کد پیامکی وارد می‌شود.")
                elif saved.phone:
                    messages.warning(request, "این کاربر فقط با پیامک وارد می‌شود، اما «ورود با پیامک» هنوز فعال/تنظیم نشده است؛ از منوی «پیامک» آن را تنظیم کنید.")
            if invite:
                return redirect(reverse("dashboard:users_link", args=[saved.pk]) + "?invite=1")
            return redirect(reverse("dashboard:users_list"))
        return self.render(form, user, status=400)


class UserLinkView(AdminOnlyMixin, TemplateView):
    """
    ساخت لینک تعیین گذرواژه برای یک کاربر (دعوت کاربر جدید یا بازیابی گذرواژهٔ فراموش‌شده).
    لینک فقط همین یک بار نشان داده و هیچ‌جا ذخیره نمی‌شود؛ مدیر آن را از هر راهی برای کاربر می‌فرستد.
    GET فقط صفحهٔ تأیید است؛ ساخت لینک (POST) ثبت می‌شود.
    """

    template_name = "dashboard/user_link.html"

    def get_user(self):
        from apps.accounts.models import User

        return get_object_or_404(User, pk=self.kwargs["pk"])

    def get(self, request, *args, **kwargs):
        user = self.get_user()
        if request.GET.get("invite"):  # بلافاصله بعد از ساخت کاربرِ «دعوتی»: خودکار لینک را بساز
            return self.make(request, user, invite=True)
        return render(request, self.template_name, self.get_context_data(edited=user, link=""))

    def post(self, request, *args, **kwargs):
        return self.make(request, self.get_user(), invite=False)

    def make(self, request, user, invite):
        from django.conf import settings

        if not user.is_active:
            messages.error(request, "حساب این کاربر غیرفعال است؛ ابتدا آن را فعال کنید تا بتواند گذرواژه بگذارد.")
            return redirect(reverse("dashboard:users_edit", args=[user.pk]))
        link = make_access_link(request, user)
        activity.log(request.user, activity.A.PASSWORD, user, module="کاربران",
                     detail="لینک دعوت ساخته شد" if invite else "لینک بازنشانی گذرواژه ساخته شد")
        days = max(1, getattr(settings, "PASSWORD_RESET_TIMEOUT", 259200) // 86400)
        resp = render(request, self.template_name, self.get_context_data(edited=user, link=link, invite=invite, days=days))
        resp["Cache-Control"] = "no-store, private"
        return resp


class UserDeleteView(AdminOnlyMixin, TemplateView):
    """
    حذف دائمی کاربر. محتوای او می‌ماند (نام ثبت‌کننده خالی می‌شود). مدیر خودش و آخرین مدیر فعال حذف نمی‌شوند.
    راه امن‌تر: غیرفعال‌کردن حساب (سابقه حفظ و هر وقت خواستید فعال می‌شود).
    """

    template_name = "dashboard/user_delete.html"

    def get_user(self):
        from apps.accounts.models import User

        return get_object_or_404(User, pk=self.kwargs["pk"])

    def blocked_reason(self, user):
        from apps.accounts.models import Role

        if user.pk == self.request.user.pk:
            return "حساب خودتان را نمی‌توانید حذف کنید."
        if user.role == Role.ADMIN and user.is_active and _active_admin_count(exclude_pk=user.pk) == 0:
            return "این آخرین مدیر فعال است و حذف نمی‌شود."
        return ""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = kwargs["edited"]
        from apps.core.models import PublishStatus  # noqa: F401

        made = 0
        for m in REGISTRY.values():
            if _model_has(m.model, "created_by"):
                made += m.model._default_manager.filter(created_by=user).count()
        ctx.update(made_count=made, blocked=self.blocked_reason(user))
        return ctx

    def get(self, request, *args, **kwargs):
        user = self.get_user()
        return render(request, self.template_name, self.get_context_data(edited=user))

    def post(self, request, *args, **kwargs):
        user = self.get_user()
        reason = self.blocked_reason(user)
        if reason:
            messages.error(request, reason)
            return redirect(reverse("dashboard:users_delete", args=[user.pk]))
        label, uid = str(user), user.pk
        try:
            user.delete()
        except ProtectedError:
            messages.error(request, f"«{label}» حذف نشد چون مورد دیگری به او وابسته است. به‌جای حذف، حسابش را غیرفعال کنید.")
            return redirect(reverse("dashboard:users_delete", args=[uid]))
        activity.log(request.user, activity.A.PURGE, label=label, module="کاربران", object_id=uid)
        messages.success(request, f"کاربر «{label}» برای همیشه حذف شد. محتوایی که ثبت کرده بود سر جایش مانده است.")
        return redirect(reverse("dashboard:users_list"))


class UserBulkView(AdminOnlyMixin, View):
    """فعال/غیرفعال‌کردن گروهی کاربران (خودِ مدیر و آخرین مدیر فعال هرگز غیرفعال نمی‌شوند)."""

    http_method_names = ["post"]

    def post(self, request):
        from apps.accounts.models import Role, User

        action = request.POST.get("action", "")
        ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()][:200]
        back = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(back, {request.get_host()}, require_https=request.is_secure()):
            back = reverse("dashboard:users_list")
        if action not in ("activate", "deactivate"):
            raise Http404
        if not ids:
            messages.warning(request, "هیچ کاربری انتخاب نشده بود.")
            return redirect(back)
        want = action == "activate"
        done = skipped = 0
        for u in User.objects.filter(pk__in=ids):
            if u.is_active == want:
                continue
            if not want and (u.pk == request.user.pk or (u.role == Role.ADMIN and _active_admin_count(exclude_pk=u.pk) == 0)):
                skipped += 1
                continue
            u.is_active = want
            u.save(update_fields=["is_active"])
            activity.log(request.user, activity.A.UPDATE, u, module="کاربران", detail="فعال شد (گروهی)" if want else "غیرفعال شد (گروهی)")
            done += 1
        word = "فعال" if want else "غیرفعال"
        if done:
            messages.success(request, f"{done} حساب {word} شد." + (f" ({skipped} حساب به دلیل محافظت از مدیر، تغییر نکرد.)" if skipped else ""))
        elif skipped:
            messages.error(request, "حساب خودتان و آخرین مدیر فعال را نمی‌توان غیرفعال کرد.")
        else:
            messages.info(request, f"همهٔ حساب‌های انتخاب‌شده از قبل {word} بودند.")
        return redirect(back)


@method_decorator(sensitive_post_parameters(), name="post")
class PasswordChangeView(DashboardAccessMixin, TemplateView):
    """تغییر گذرواژهٔ خود (برای هر نقشی که به داشبورد دسترسی دارد)."""

    template_name = "dashboard/password.html"

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name, self.get_context_data(form=PasswordChangeForm(request.user)))

    def post(self, request, *args, **kwargs):
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            activity.log(user, activity.A.PASSWORD, user, module="کاربران", detail="گذرواژهٔ خود را تغییر داد")
            messages.success(request, "گذرواژهٔ شما با موفقیت تغییر کرد.")
            return redirect(reverse("dashboard:home"))
        return render(request, self.template_name, self.get_context_data(form=form), status=400)
