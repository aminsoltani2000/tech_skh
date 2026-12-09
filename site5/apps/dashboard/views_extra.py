"""سطل زباله، دفتر فعالیت‌ها، پاک‌سازی فایل‌های بلااستفاده و بارگذاری تصویر داخل ویرایشگر متن."""
import csv
import os
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db.models import ProtectedError, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.core import trash
from apps.core.validators import AllowedFileType

from . import activity, stats
from .models import ActivityLog
from .registry import REGISTRY
from .views import AdminOnlyMixin, DashboardAccessMixin


# ───────────────────────── سطل زباله ─────────────────────────
class TrashView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/trash.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        key = self.request.GET.get("module", "")
        rows = stats.trash_rows(key if key in REGISTRY else None)
        orphans = cache.get_or_set("dash:orphans", trash.find_orphan_media, 120)
        ctx.update(
            rows=rows, current_module=key, modules=[m for m in REGISTRY.values() if any(f.name == "deleted_at" for f in m.model._meta.get_fields())],
            total_size=sum(r["size"] for r in rows), orphan_count=len(orphans), orphan_size=sum(s for _, s in orphans),
            purge_days=getattr(settings, "TRASH_PURGE_DAYS", 30),
        )
        return ctx

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action", "")
        if action == "cleanup_media":
            n, size = trash.delete_orphan_media()
            cache.delete("dash:orphans")
            activity.log(request.user, activity.A.CLEANUP, label="فایل‌های بلااستفاده", detail=f"{n} فایل، {size} بایت")
            messages.success(request, f"{n} فایل بلااستفاده پاک شد.")
            return redirect("dashboard:trash")

        picked = []
        if action == "empty":
            picked = [(r["module"], r["obj"]) for r in stats.trash_rows(limit=2000)]
        else:
            wanted = set(request.POST.getlist("ids"))
            picked = [(r["module"], r["obj"]) for r in stats.trash_rows(limit=2000) if r["key"] in wanted]
        if not picked:
            messages.warning(request, "هیچ موردی انتخاب نشده بود.")
            return redirect("dashboard:trash")

        done = failed = 0
        for module, obj in picked:
            label = str(obj)
            if action == "restore":
                trash.restore_object(obj, request.user)
                activity.log(request.user, activity.A.RESTORE, obj, module=module.title)
                done += 1
            elif action in ("purge", "empty"):
                try:
                    trash.purge_object(obj)
                except ProtectedError:
                    failed += 1
                    continue
                activity.log(request.user, activity.A.PURGE, label=label, module=module.title)
                done += 1
            else:
                raise PermissionDenied
        stats.bump_trash()
        verb = "بازیابی" if action == "restore" else "برای همیشه حذف"
        msg = f"{done} مورد {verb} شد."
        if failed:
            msg += f" ({failed} مورد چون مورد دیگری به آن وابسته است حذف نشد.)"
        messages.success(request, msg)
        return redirect("dashboard:trash")


# ───────────────────────── دفتر فعالیت‌ها ─────────────────────────
def _csv_safe(value):
    """جلوگیری از اجرای فرمول در Excel (CSV Injection): سلول‌هایی که با = + - @ شروع می‌شوند."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


class ActivityView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/activity.html"
    per_page = 50
    export_limit = 5000

    def filtered(self):
        g = self.request.GET
        qs = ActivityLog.objects.all()
        action = g.get("action", "")
        if action in ActivityLog.Action.values:
            qs = qs.filter(action=action)
        user = g.get("user", "").strip()[:150]
        if user:
            qs = qs.filter(username__icontains=user)
        module = g.get("module", "").strip()[:60]
        if module:
            qs = qs.filter(module=module)
        object_id = g.get("object_id", "")
        if object_id.isdigit():
            qs = qs.filter(object_id=int(object_id))
        days = g.get("days", "")
        if days.isdigit() and int(days) in (1, 7, 30):
            qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=int(days)))
        q = g.get("q", "").strip()[:100]
        if q:
            qs = qs.filter(Q(object_repr__icontains=q) | Q(detail__icontains=q))
        return qs, {"action": action, "user": user, "module": module, "days": days, "q": q, "object_id": object_id}

    def get(self, request, *args, **kwargs):
        if request.GET.get("export") == "csv":
            return self.export_csv(request)
        return super().get(request, *args, **kwargs)

    def export_csv(self, request):
        from apps.core.jalali import format_jalali

        qs, _f = self.filtered()
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="activity-log.csv"'
        resp["Cache-Control"] = "no-store"
        resp.write("\ufeff")  # تا Excel فارسی را درست بخواند
        w = csv.writer(resp)
        w.writerow(["زمان", "کاربر", "کار", "بخش", "مورد", "توضیح"])
        for a in qs[: self.export_limit]:
            w.writerow([_csv_safe(format_jalali(a.created_at, with_time=True)), _csv_safe(a.username), _csv_safe(a.get_action_display()),
                        _csv_safe(a.module), _csv_safe(a.object_repr), _csv_safe(a.detail)])
        activity.log(request.user, activity.A.CLEANUP, label="خروجی گزارش فعالیت‌ها", module="گزارش", detail="دریافت فایل CSV")
        return resp

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        qs, f = self.filtered()
        page = Paginator(qs, self.per_page).get_page(self.request.GET.get("page"))
        modules = list(ActivityLog.objects.exclude(module="").values_list("module", flat=True).distinct().order_by("module"))
        ctx.update(page_obj=page, actions=ActivityLog.Action.choices, modules=modules, f_action=f["action"], f_user=f["user"],
                   f_module=f["module"], f_days=f["days"], f_q=f["q"], f_object=f["object_id"], total=page.paginator.count)
        return ctx


# ───────────────────────── بارگذاری تصویر داخل ویرایشگر ─────────────────────────
class EditorImageUploadView(DashboardAccessMixin, View):
    """POST (فایل `image`) ← JSON {url}. تصویر در media/editor/سال/ماه/uuid.ext ذخیره می‌شود."""

    http_method_names = ["post"]

    def post(self, request):
        f = request.FILES.get("image")
        if not f:
            return JsonResponse({"error": "فایلی ارسال نشد."}, status=400)
        try:
            AllowedFileType("image")(f)
        except ValidationError as e:
            return JsonResponse({"error": " ".join(e.messages)}, status=400)
        ext = os.path.splitext(f.name)[1].lower()
        now = timezone.now()
        name = f"{trash.EDITOR_DIR}/{now:%Y/%m}/{uuid.uuid4().hex}{ext}"
        saved = default_storage.save(name, ContentFile(f.read()))
        return JsonResponse({"url": default_storage.url(saved)})
