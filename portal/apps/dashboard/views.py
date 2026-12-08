import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, ProtectedError, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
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
        return qs.order_by(self.current_sort(), "-id")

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
            })
        counts = dict(self.scoped_queryset().order_by().values_list("status").annotate(n=Count("pk", distinct=True)))
        ctx.update(
            rows=rows, can_create=perms.can_create(user, self.module), statuses=PublishStatus.choices,
            current_status=self.request.GET.get("status", ""), q=self.request.GET.get("q", ""),
            status_counts=counts, total_count=sum(counts.values()),
            has_views=_model_has(model, "view_count"), has_cover=_model_has(model, "cover_image"),
            has_title=_model_has(model, "title"), has_flags=_model_has(model, "is_featured"),
            sorts=self.sort_options(), current_sort=self.current_sort(),
            can_bulk=perms.can_change_status(user) or any(r["can_delete"] for r in rows),
        )
        return ctx


# ───────────────────────── عملیات گروهی ─────────────────────────
class ModuleBulkView(ModuleMixin, View):
    """انتشار/بایگانی/پیش‌نویس (فقط مدیر) و حذف گروهی (هر کس هر رکوردی که خودش مجاز به حذفش است)."""

    http_method_names = ["post"]

    def post(self, request):
        action = request.POST.get("action", "")
        ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()][:200]
        back = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(back, {request.get_host()}, require_https=request.is_secure()):
            back = reverse(f"dashboard:{self.module.url_name}_list")
        if not ids:
            messages.warning(request, "هیچ موردی انتخاب نشده بود.")
            return redirect(back)
        objs = list(self.scoped_queryset().filter(pk__in=ids))
        done = 0
        if action in ACTIONS:
            if not perms.can_change_status(request.user):
                raise PermissionDenied
            for obj in objs:
                set_status(obj, request.user, ACTIONS[action])
                activity.log(request.user, activity.A.STATUS, obj, module=self.module.title,
                             detail=obj.get_status_display())
                done += 1
            messages.success(request, f"وضعیت {done} مورد تغییر کرد.")
        elif action == "delete":
            for obj in objs:
                if perms.can_delete(request.user, self.module, obj):
                    soft_delete(obj, request.user)
                    activity.log(request.user, activity.A.DELETE, obj, module=self.module.title)
                    done += 1
            stats.bump_trash()
            messages.success(request, f"{done} مورد به سطل زباله رفت." + (" (بقیه اجازهٔ حذف نداشتند.)" if done < len(objs) else ""))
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
            try:
                obj = save_with_formsets(user=request.user, form=form, formsets=list(formsets.values()))
            except Exception:  # noqa: BLE001
                logger.exception("dashboard save failed: %s", self.module.key)
                form.add_error(None, "ذخیره‌سازی ناموفق بود. دوباره تلاش کنید؛ اگر تکرار شد به مدیر سامانه اطلاع دهید.")
            else:
                activity.log(request.user, activity.A.UPDATE if not self.is_new else activity.A.CREATE, obj,
                             module=self.module.title)
                messages.success(request, f"«{obj}» ذخیره شد.")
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

    # راهنما و برچسب دکمهٔ «افزودن» هر بخشِ ردیفی (بخش‌های بدون تعریف: بدون راهنما)
    FORMSET_TEXTS = {
        "attachments": {"hint": "فایل، تصویر، فیلم یا لینک اضافه کنید", "add_label": "افزودن ردیف"},
        "options": {"hint": "گزینهٔ درست را تیک بزنید", "add_label": "افزودن گزینه"},
        "participants": {
            "hint": "از فهرست انتخاب کنید یا نام و نام خانوادگیِ فرد جدید را بنویسید",
            "add_label": "افزودن مدرس / مجری",
        },
    }

    def layout(self, form):
        placed = {n for _t, names in self.SIDE_GROUPS for n in names}
        main = [f for f in form.visible_fields() if f.name not in placed]
        side = []
        for title, names in self.SIDE_GROUPS:
            fields = [form[n] for n in names if n in form.fields and not form[n].is_hidden]
            if fields:
                side.append({"title": title, "fields": fields})
        return main, side

    def render(self, form, formsets, status=200):
        media = form.media
        for fs in formsets.values():
            media += fs.media  # جاوااسکریپت/CSS ویجت‌ها (ویرایشگر، انتخابگر تاریخ) یک‌بار و بدون تکرار
        main, side = self.layout(form)
        blocks = [
            {"name": n, "fs": fs, "title": fs.model._meta.verbose_name_plural,
             **self.FORMSET_TEXTS.get(n, {"hint": "", "add_label": "افزودن ردیف"})}
            for n, fs in formsets.items()
        ]
        ctx = self.get_context_data(
            form=form, formsets=formsets, formset_blocks=blocks, main_fields=main, side_groups=side,
            obj=self.obj, is_new=self.is_new, media=media,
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
            messages.success(request, "ذخیره شد.")
        return redirect(reverse("dashboard:contact_detail", args=[msg.pk]))


# ───────────────────────── کاربران (فقط مدیر) ─────────────────────────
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
        q = self.request.GET.get("q", "").strip()[:100]
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q))
        return qs.order_by("-is_active", "role", "username")

    def paginate_queryset(self, queryset, page_size):
        paginator = self.get_paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get("page"))
        return paginator, page, page.object_list, page.has_other_pages()

    def get_context_data(self, **kwargs):
        from apps.accounts.models import Role

        ctx = super().get_context_data(**kwargs)
        ctx.update(roles=Role.choices, current_role=self.request.GET.get("role", ""), q=self.request.GET.get("q", ""))
        return ctx


class UserFormView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/user_form.html"

    def get_user(self):
        from apps.accounts.models import User

        pk = self.kwargs.get("pk")
        return get_object_or_404(User, pk=pk) if pk else None

    def render(self, form, user, status=200):
        ctx = self.get_context_data(form=form, edited=user, is_new=user is None)
        return render(self.request, self.template_name, ctx, status=status)

    def get(self, request, *args, **kwargs):
        user = self.get_user()
        return self.render(UserForm(instance=user, acting_user=request.user), user)

    def post(self, request, *args, **kwargs):
        user = self.get_user()
        form = UserForm(request.POST, instance=user, acting_user=request.user)
        if form.is_valid():
            was_new = user is None
            saved = form.save()
            activity.log(request.user, activity.A.CREATE if was_new else activity.A.UPDATE, saved, module="کاربران")
            if saved.pk == request.user.pk and form.cleaned_data.get("password1"):
                update_session_auth_hash(request, saved)  # با تغییر گذرواژهٔ خودتان از سامانه بیرون نمی‌افتید
            messages.success(request, f"کاربر «{saved}» ذخیره شد.")
            return redirect(reverse("dashboard:users_list"))
        return self.render(form, user, status=400)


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
            messages.success(request, "گذرواژه تغییر کرد.")
            return redirect(reverse("dashboard:home"))
        return render(request, self.template_name, self.get_context_data(form=form), status=400)
