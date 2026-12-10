"""صفحه‌های داشبورد بخش «گواهی‌ها و تقدیرنامه‌ها» (آدرس‌ها: /dashboard/certificates/...)."""
import io
import json
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.contrib.auth import get_user_model
from django.db.models import Count, ProtectedError, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.views.generic import TemplateView

from apps.core.ratelimit import hit
from apps.dashboard import activity
from apps.dashboard.views import DashboardAccessMixin

from . import design as dz
from . import permissions as cperms
from . import rendering, services
from .fonts import default_family, family_names, list_fonts, make_resolver
from .forms import ExcelReplaceForm, JobCreateForm, JobSettingsForm, RowEditForm, SignerForm, TemplateForm
from .models import CertProject, CertTemplate, ProjectStatus, Signer

logger = logging.getLogger(__name__)
A = activity.A
MODULE = "certificates"
ROWS_PER_PAGE = 25
PREVIEW_WIDTH = services.PREVIEW_WIDTH


def _log(user, action, obj=None, detail="", label=None):
    activity.log(user, action, obj, module=MODULE, detail=detail, label=label)


# ───────────────────────── پایه ─────────────────────────
class CertMixin(DashboardAccessMixin):
    """ورود + نقش داشبورد + تیک «گواهی و تقدیرنامه». admin_only=True یعنی فقط مدیر."""

    admin_only = False
    tab = "make"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.has_dashboard_access:
            if not cperms.can_use(request.user) or (self.admin_only and not cperms.is_admin(request.user)):
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["tab"] = self.tab
        ctx["cert_admin"] = cperms.is_admin(self.request.user)
        return ctx


def _require_cert_user(request):
    if not request.user.is_authenticated or not cperms.can_use(request.user):
        raise PermissionDenied


def _job_or_404(request, pk):
    job = services.Job.load(pk, request.user)
    if job is None:
        raise Http404
    return job


def _template_or_404(request, pk):
    return get_object_or_404(cperms.templates_for(request.user), pk=pk)


def _json_body(request):
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _err(msg, status=400):
    return JsonResponse({"ok": False, "message": msg}, status=status)


def _limit(request, scope, n=120):
    if not hit(scope, request.user.pk, n, 60):
        return HttpResponse("تعداد درخواست‌ها زیاد است؛ کمی صبر کنید.", status=429)
    return None


# ───────────────────────── پروژه‌ها ─────────────────────────
def _project_urls(project, request):
    return {"receipt": services.receipt_url(project.public_slug, request)}


class HomeView(CertMixin, TemplateView):
    """فهرست پروژه‌ها + ساخت پروژهٔ جدید. همکار فقط پروژه‌های خودش را می‌بیند؛ مدیر همه را (با فیلتر مالک)."""

    template_name = "certificates/dashboard/home.html"

    def _form(self, data=None, files=None):
        return JobCreateForm(data, files, templates=cperms.templates_for(self.request.user).filter(is_active=True))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        form = kwargs.get("form") or self._form()
        ctx["form"] = form
        ctx["has_templates"] = form.fields["template"].queryset.exists()
        qs = cperms.projects_for(self.request.user).select_related("template", "owner").annotate(
            n_people=Count("participants", distinct=True), n_certs=Count("certificates", distinct=True))
        st = self.request.GET.get("status", "")
        if st in ProjectStatus.values:
            qs = qs.filter(status=st)
        owner = self.request.GET.get("owner", "")
        if cperms.is_admin(self.request.user) and owner.isdigit():
            qs = qs.filter(owner_id=int(owner))
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
        ctx["projects"] = list(qs)
        ctx["statuses"] = ProjectStatus.choices
        ctx["flt_status"], ctx["flt_owner"], ctx["q"] = st, owner, q
        if cperms.is_admin(self.request.user):
            ctx["owners"] = list(get_user_model().objects.filter(pk__in=CertProject.objects.values("owner_id")).order_by("username"))
        ctx["max_rows"] = settings.CERT_MAX_ROWS
        return ctx

    def post(self, request, *args, **kwargs):
        form = self._form(request.POST, request.FILES)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        columns, rows, sheet = form.parsed
        job = services.Job.create(request.user, form.cleaned_data["template"], form.cleaned_data["title"].strip(),
                                  columns, rows, sheet, form.cleaned_data["description"].strip())
        _log(request.user, A.CREATE, job.project, detail=f"ساخت پروژهٔ گواهی ({len(rows)} فرد)")
        messages.success(request, f"فایل خوانده شد: {len(rows)} ردیف و {len(columns)} ستون. ستون‌ها را با متغیرهای قالب تطبیق دهید.")
        return redirect("certs:project", pk=job.pk)


def _progress_step(job):
    """مرحلهٔ فعلی از ۶: ۱ اطلاعات پروژه، ۲ افراد، ۳ بررسی داده، ۴ قالب، ۵ پیش‌نمایش، ۶ فعال‌سازی."""
    if job.project.status == ProjectStatus.ACTIVE:
        return 6
    tpl = job.template
    if job.row_count == 0:
        return 2
    if tpl is None or not tpl.design:
        return 4
    if job.blockers():
        return 3
    return 5


class ProjectView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/project.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        job = _job_or_404(self.request, self.kwargs["pk"])
        project, tpl = job.project, job.template
        job.refresh_status()
        rows = job.rows()
        n_err = sum(1 for r in rows if r.has_error and not r.skipped)
        n_skip = sum(1 for r in rows if r.skipped)
        n_ok = sum(1 for r in rows if r.included)
        n_warn = sum(1 for r in rows if r.included and r.problems)
        n_issued = sum(1 for r in rows if r.issued)
        n_revoked = sum(1 for r in rows if r.cert_status == "revoked")
        mapping = job.mapping_state()
        for i, m in enumerate(mapping):
            m["i"] = i

        flt, q = self.request.GET.get("f", ""), self.request.GET.get("q", "").strip()
        shown = rows
        if flt == "error":
            shown = [r for r in shown if r.has_error and not r.skipped]
        elif flt == "skipped":
            shown = [r for r in shown if r.skipped]
        elif flt == "warn":
            shown = [r for r in shown if r.problems and not r.has_error]
        elif flt == "revoked":
            shown = [r for r in shown if r.cert_status == "revoked"]
        if q:
            ql = dz.norm_name(q)
            shown = [r for r in shown if ql in dz.norm_name(r.name) or ql in dz.norm_name(" ".join(r.data.values()))
                     or ql in dz.norm_name(r.serial)]
        page = Paginator(shown, ROWS_PER_PAGE).get_page(self.request.GET.get("page"))

        pv = None
        try:
            pv = job.row(int(self.request.GET.get("row", "")))
        except ValueError:
            pass
        if pv is None:
            pv = next((r for r in rows if r.included), rows[0] if rows else None)
        prev_r = job.row(pv.n - 1) if pv else None
        next_r = job.row(pv.n + 1) if pv else None

        blockers = job.blockers()
        included = [r for r in rows if r.included]
        size = int(getattr(settings, "CERT_DOWNLOAD_CHUNK", 100))
        parts = [{"n": i + 1, "a": a + 1, "b": b} for i, (a, b) in enumerate(services.chunk_ranges(len(included), size))]
        since = timezone.now() - timedelta(days=30)
        stats = dict(project.access_logs.filter(created_at__gte=since).values_list("kind").annotate(c=Count("id")))
        ctx.update(
            job=job, project=project, tpl=tpl, rows=page.object_list, page_obj=page, flt=flt, q=q, total=len(rows),
            n_err=n_err, n_skip=n_skip, n_ok=n_ok, n_warn=n_warn, n_issued=n_issued, n_revoked=n_revoked,
            mapping=mapping, columns=job.columns, pv=pv, prev_r=prev_r, next_r=next_r, blockers=blockers, parts=parts,
            sample_cols=job.columns[:4], step=_progress_step(job), locked=project.is_locked,
            can_replace=not project.certificates.exists(), stats=stats,
            urls=_project_urls(project, self.request),
            tpl_locked=bool(tpl and cperms.template_is_locked(tpl)),
            statuses=ProjectStatus,
            form=kwargs.get("form") or JobSettingsForm(columns=job.columns, initial={
                "title": job.title, "description": project.description, "issuer_name": project.issuer_name,
                "issue_date": job.issue_date, "serial_prefix": job.serial_prefix, "serial_start": job.serial_start,
                "name_pattern": job.name_pattern, "national_col": project.national_col,
                "personnel_col": project.personnel_col, "lookup_mode": project.lookup_mode,
                "ignore_warnings": project.ignore_warnings}),
            replace_form=ExcelReplaceForm(),
        )
        return ctx


def _lock_guard(request, job):
    if job.project.is_locked:
        messages.error(request, "پروژه فعال است و قفل شده؛ برای تغییر ابتدا آن را غیرفعال کنید.")
        return redirect("certs:project", pk=job.pk)
    return None


@never_cache
@require_POST
def project_settings(request, pk):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    form = JobSettingsForm(request.POST, columns=job.columns)
    if not form.is_valid():
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        return redirect("certs:project", pk=job.pk)
    cd = form.cleaned_data
    if job.project.is_locked:   # پروژهٔ فعال: فقط اطلاعات توصیفی و روش دریافت
        job.update(title=cd["title"].strip(), description=cd["description"].strip(),
                   issuer_name=cd["issuer_name"].strip(), lookup_mode=cd["lookup_mode"])
        messages.success(request, "اطلاعات پروژه ذخیره شد. (تنظیمات صدور تا زمانی که پروژه فعال است قفل می‌ماند.)")
        return redirect("certs:project", pk=job.pk)
    cols = set(job.columns)
    chosen = {}
    for i in range(len(job.mapping_state())):
        var, col = request.POST.get(f"var_{i}", ""), request.POST.get(f"col_{i}", "")
        if var and col in cols:
            chosen[var] = col
    job.update(
        title=cd["title"].strip(), description=cd["description"].strip(), issuer_name=cd["issuer_name"].strip(),
        issue_date=cd["issue_date"], serial_prefix=cd["serial_prefix"], serial_start=cd["serial_start"],
        name_pattern=cd["name_pattern"].strip(), column_map=chosen, national_col=cd["national_col"],
        personnel_col=cd["personnel_col"], lookup_mode=cd["lookup_mode"], ignore_warnings=cd["ignore_warnings"])
    _log(request.user, A.UPDATE, job.project, detail="تنظیمات پروژهٔ گواهی")
    messages.success(request, "تنظیمات ذخیره و ردیف‌ها دوباره بررسی شد.")
    return redirect("certs:project", pk=job.pk)


@never_cache
@require_POST
def project_excel(request, pk):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    if (r := _lock_guard(request, job)) is not None:
        return r
    if job.project.certificates.exists():
        messages.error(request, "برای این پروژه قبلاً گواهی صادر شده؛ جایگزینی فایل افراد ممکن نیست (گواهی‌ها را ابطال کنید یا پروژهٔ جدید بسازید).")
        return redirect("certs:project", pk=job.pk)
    form = ExcelReplaceForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        return redirect("certs:project", pk=job.pk)
    columns, rows, sheet = form.parsed
    job.replace_rows(columns, rows, sheet)
    _log(request.user, A.UPDATE, job.project, detail=f"جایگزینی فهرست افراد ({len(rows)} ردیف)")
    messages.success(request, f"فایل جدید خوانده شد: {len(rows)} ردیف. تطبیق ستون‌ها را بررسی کنید.")
    return redirect("certs:project", pk=job.pk)


@never_cache
@require_POST
def project_rows(request, pk):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    action = request.POST.get("action", "")
    rows = job.rows()
    if action == "skip_errors":
        job.set_skipped([r.n for r in rows if r.has_error], True)
        messages.success(request, "ردیف‌های دارای خطا کنار گذاشته شد.")
    elif action == "unskip_all":
        job.set_skipped([r.n for r in rows if r.skipped], False)
        messages.success(request, "همهٔ ردیف‌ها برگردانده شد.")
    elif action in ("skip", "unskip"):
        try:
            n = int(request.POST.get("n", ""))
        except ValueError:
            raise Http404 from None
        row = job.row(n)
        if row is None:
            raise Http404
        if action == "skip" and row.issued:
            messages.error(request, "برای این ردیف گواهی صادر شده؛ به‌جای کنار گذاشتن، گواهی را ابطال کنید.")
        else:
            job.set_skipped([n], action == "skip")
    else:
        raise Http404
    nxt = request.POST.get("next", "")
    base = f"/dashboard/certificates/project/{job.pk}/"
    return redirect(nxt if nxt.startswith(base) else reverse("certs:project", args=[job.pk]))


@never_cache
def project_row_edit(request, pk, n):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    row = job.row(n)
    if row is None:
        raise Http404
    if request.method == "POST":
        form = RowEditForm(request.POST, columns=job.columns, initial_data=row.data)
        if form.is_valid():
            job.update_row(n, form.values())
            _log(request.user, A.UPDATE, job.project, detail=f"ویرایش ردیف {n} فهرست افراد")
            job.refresh_status()
            messages.success(request, "ردیف ذخیره شد.")
            return redirect("certs:project", pk=job.pk)
    else:
        form = RowEditForm(columns=job.columns, initial_data=row.data)
    from django.shortcuts import render

    return render(request, "certificates/dashboard/row_form.html", {
        "job": job, "project": job.project, "row": row, "form": form, "tab": "make", "cert_admin": cperms.is_admin(request.user)})


@never_cache
@require_POST
def project_activate(request, pk):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    if job.project.status == ProjectStatus.ACTIVE:
        return redirect("certs:project", pk=job.pk)
    try:
        n = services.activate(job)
    except services.ActivationError as exc:
        messages.error(request, str(exc))
        return redirect("certs:project", pk=job.pk)
    _log(request.user, A.UPDATE, job.project, detail=f"فعال‌سازی پروژه و صدور {n} شناسنامهٔ گواهی")
    messages.success(request, f"پروژه فعال شد و {n} گواهی ثبت شد. لینک دریافت گواهی برای افراد آماده است.")
    return redirect("certs:project", pk=job.pk)


@never_cache
@require_POST
def project_status(request, pk):
    """غیرفعال/فعال‌مجدد دریافت عمومی و بایگانی."""
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    action = request.POST.get("action", "")
    p = job.project
    if action == "deactivate" and p.status == ProjectStatus.ACTIVE:
        p.status = ProjectStatus.INACTIVE
        msg = "پروژه غیرفعال شد؛ افراد دیگر نمی‌توانند گواهی دریافت کنند (استعلام QR همچنان کار می‌کند)."
    elif action == "archive" and p.status != ProjectStatus.ACTIVE:
        p.status = ProjectStatus.ARCHIVED
        msg = "پروژه بایگانی شد."
    elif action == "unarchive" and p.status == ProjectStatus.ARCHIVED:
        p.status = ProjectStatus.INACTIVE if p.certificates.exists() else ProjectStatus.CONFIGURING
        msg = "پروژه از بایگانی بیرون آمد."
    else:
        messages.error(request, "این تغییر وضعیت در حالت فعلی پروژه ممکن نیست.")
        return redirect("certs:project", pk=job.pk)
    p.save(update_fields=["status", "updated_at"])
    if p.status == ProjectStatus.CONFIGURING:
        job.refresh_status()
    _log(request.user, A.UPDATE, p, detail=f"وضعیت پروژه: {p.get_status_display()}")
    messages.success(request, msg)
    return redirect("certs:project", pk=job.pk)


@never_cache
@require_POST
def cert_revoke(request, pk, n):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    part = job.participant(n)
    cert = getattr(part, "certificate", None) if part else None
    if cert is None:
        raise Http404
    revoke = request.POST.get("action", "revoke") == "revoke"
    services.set_certificate_status(cert, request.user, revoke, request.POST.get("reason", "").strip())
    _log(request.user, A.UPDATE, job.project, detail=f"{'ابطال' if revoke else 'بازگردانی'} گواهی {cert.serial}")
    messages.success(request, f"گواهی {cert.serial} {'باطل شد' if revoke else 'دوباره معتبر شد'}.")
    return redirect(request.POST.get("next") if request.POST.get("next", "").startswith(f"/dashboard/certificates/project/{job.pk}/")
                    else reverse("certs:project", args=[job.pk]))


class ProjectDeleteView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/confirm_delete.html"

    def _job(self):
        return _job_or_404(self.request, self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        job = self._job()
        ctx.update(obj=job.project, kind="project", back=reverse("certs:project", args=[job.pk]),
                   issued=job.project.certificates.count())
        return ctx

    def post(self, request, pk):
        job = self._job()
        if job.project.is_locked:
            messages.error(request, "پروژهٔ فعال حذف نمی‌شود؛ ابتدا آن را غیرفعال کنید.")
            return redirect("certs:project", pk=job.pk)
        title = job.title
        _log(request.user, A.PURGE, None, label=title, detail="پروژهٔ گواهی (با افراد و گواهی‌ها)")
        job.project.delete()
        messages.success(request, f"پروژهٔ «{title}» حذف شد.")
        return redirect("certs:home")


@never_cache
def project_preview(request, pk, n):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    row = job.row(n)
    if row is None or job.template is None:
        raise Http404
    if (resp := _limit(request, "certimg")) is not None:
        return resp
    try:
        data = services.jpeg_bytes(job, row, request, max_width=PREVIEW_WIDTH)
    except services.TemplateFileError:
        return HttpResponse("فایل تصویر قالب یا امضا پیدا نشد.", status=500)
    resp = HttpResponse(data, content_type="image/jpeg")
    resp["Cache-Control"] = "private, no-store"
    return resp


@never_cache
def project_download_one(request, pk, n, fmt):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    row = job.row(n)
    if fmt not in ("pdf", "png") or row is None or job.template is None:
        raise Http404
    if job.blockers() or not row.included:
        messages.error(request, "ابتدا مشکلات این پروژه را برطرف کنید.")
        return redirect("certs:project", pk=job.pk)
    if (resp := _limit(request, "certdl", 60)) is not None:
        return resp
    try:
        data = services.pdf_bytes(job, row, request) if fmt == "pdf" else services.png_bytes(job, row, request)
    except services.TemplateFileError:
        messages.error(request, "فایل تصویر قالب یا امضا پیدا نشد.")
        return redirect("certs:project", pk=job.pk)
    return FileResponse(io.BytesIO(data), as_attachment=True, filename=f"certificate-{job.pk}-{row.n}.{fmt}",
                        content_type="application/pdf" if fmt == "pdf" else "image/png")


@never_cache
def project_download(request, pk):
    """دانلود گروهی (ZIP از PDFهای جدا): ?part=N (هر قسمت حداکثر CERT_DOWNLOAD_CHUNK گواهی). ذخیره نمی‌شود."""
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    if job.template is None:
        raise Http404
    if job.blockers():
        messages.error(request, "ابتدا مشکلات این پروژه را برطرف کنید.")
        return redirect("certs:project", pk=job.pk)
    try:
        part = max(1, int(request.GET.get("part", "1")))
    except ValueError:
        part = 1
    included = job.included_rows()
    ranges = services.chunk_ranges(len(included), int(getattr(settings, "CERT_DOWNLOAD_CHUNK", 100)))
    if part > len(ranges):
        raise Http404
    if (resp := _limit(request, "certbulk", 12)) is not None:
        return resp
    a, b = ranges[part - 1]
    try:
        fh = services.build_zip(job, included[a:b], request)
    except services.TemplateFileError:
        messages.error(request, "فایل تصویر قالب یا امضا پیدا نشد.")
        return redirect("certs:project", pk=job.pk)
    _log(request.user, A.UPDATE, job.project, detail=f"ساخت گروهی گواهی (ZIP، قسمت {part})")
    return FileResponse(fh, as_attachment=True, filename=f"certificates-{job.pk}-part{part}.zip", content_type="application/zip")


# ───────────────────────── قالب‌ها ─────────────────────────
class TemplateListView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/template_list.html"
    tab = "templates"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        items = list(cperms.templates_for(self.request.user).select_related("created_by"))
        for t in items:
            t.editable = cperms.can_edit_template(self.request.user, t)
        ctx["templates"] = items
        return ctx


class TemplateFormView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/template_form.html"
    tab = "templates"

    def get_obj(self):
        pk = self.kwargs.get("pk")
        if pk is None:
            return None
        obj = _template_or_404(self.request, pk)
        if not cperms.can_edit_template(self.request.user, obj):
            raise PermissionDenied
        return obj

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        obj = self.get_obj()
        ctx.update(form=kwargs.get("form") or TemplateForm(instance=obj), obj=obj, is_new=obj is None)
        return ctx

    def post(self, request, *args, **kwargs):
        obj = self.get_obj()
        if obj is not None and cperms.template_is_locked(obj):
            messages.error(request, "این قالب در یک پروژهٔ فعال استفاده می‌شود و قفل است؛ از آن کپی بگیرید یا پروژه را غیرفعال کنید.")
            return redirect("certs:templates")
        form = TemplateForm(request.POST, request.FILES, instance=obj)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        saved = form.save(commit=False)
        if obj is None:
            saved.created_by = request.user
        saved.save()
        _log(request.user, A.CREATE if obj is None else A.UPDATE, saved)
        if obj is None:
            messages.success(request, "قالب ساخته شد؛ حالا متن‌ها، امضا و QR را روی آن بچینید.")
            return redirect("certs:template_design", pk=saved.pk)
        messages.success(request, "قالب ذخیره شد.")
        return redirect("certs:templates")


class TemplateDeleteView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/confirm_delete.html"
    tab = "templates"

    def _obj(self):
        obj = _template_or_404(self.request, self.kwargs["pk"])
        if not cperms.can_edit_template(self.request.user, obj):
            raise PermissionDenied
        return obj

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(obj=self._obj(), kind="template", back=reverse("certs:templates"))
        return ctx

    def post(self, request, pk):
        obj = self._obj()
        title = obj.title
        try:
            obj.delete()
        except ProtectedError:
            messages.error(request, f"قالب «{title}» در یک یا چند پروژه استفاده شده و حذف نمی‌شود؛ ابتدا آن پروژه‌ها را حذف کنید.")
            return redirect("certs:templates")
        _log(request.user, A.PURGE, None, label=title, detail="قالب گواهی")
        messages.success(request, f"قالب «{title}» حذف شد.")
        return redirect("certs:templates")


@require_POST
def template_duplicate(request, pk):
    _require_cert_user(request)
    src = _template_or_404(request, pk)
    with src.background.open("rb") as fh:
        content = ContentFile(fh.read(), name="copy.png" if src.background.name.endswith(".png") else "copy.jpg")
    copy = CertTemplate(title=f"{src.title} (کپی)"[:150], kind=src.kind, width_px=src.width_px, height_px=src.height_px,
                        design=src.design, created_by=request.user, is_active=True)
    copy.background.save(content.name, content, save=False)
    copy.save()
    _log(request.user, A.CREATE, copy, detail=f"کپی از «{src.title}»")
    messages.success(request, "قالب کپی شد؛ می‌توانید آن را آزادانه ویرایش کنید.")
    return redirect("certs:template_design", pk=copy.pk)


# ───────────────────────── طراح قالب ─────────────────────────
def _sample_values(job=None, row=None):
    """مقدارهای نمایشی طراح: ردیف واقعی (اگر کاری انتخاب شده) وگرنه خودِ نام متغیرها."""
    if job is not None and row is not None:
        v = job.values_for(row.data)
        v.update(services.row_builtin_values(job, row))
        return v
    return {services.B_SERIAL: services.SAMPLE_SERIAL, services.B_DATE: services.jalali_str(__import__("datetime").date.today()),
            services.B_TITLE: "عنوان دورهٔ آموزشی"}


def _designer_job(request, data=None):
    """پروژهٔ مرجع طراح (برای نمونهٔ واقعی)؛ همیشه با کنترل مالکیت. ?project= یا کلید project در بدنهٔ JSON."""
    pk = request.GET.get("project") or request.POST.get("project") or (data or {}).get("project") or ""
    return services.Job.load(pk, request.user) if pk else None


class TemplateDesignView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/designer.html"
    tab = "templates"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        tpl = _template_or_404(self.request, self.kwargs["pk"])
        job = _designer_job(self.request)
        row = (job.rows()[0] if job and job.rows() else None)
        locked = cperms.template_is_locked(tpl)
        editable = cperms.can_edit_template(self.request.user, tpl) and not locked
        samples = {k: rendering.clean_value(v) for k, v in _sample_values(job, row).items()}
        signers = [{"id": s.pk, "name": s.name, "title": s.title, "img": s.signature.url if s.signature else "",
                    "stamp": s.stamp.url if s.stamp else ""}
                   for s in cperms.signers_for(self.request.user).filter(Q(is_active=True) | Q(pk__in=tpl.signer_ids))]
        initial = {
            "bg": {"url": tpl.background.url, "w": tpl.width_px, "h": tpl.height_px},
            "elements": tpl.design or [],
            "fonts": list_fonts(), "defaultFont": default_family(),
            "builtin": [{"name": k, "hint": v} for k, v in dz.BUILTIN_VARIABLES.items()],
            "columns": job.columns if job else [],
            "samples": samples, "signers": signers, "readonly": not editable,
            "urls": {
                "save": reverse("certs:template_save", args=[tpl.pk]),
                "preview": reverse("certs:template_preview", args=[tpl.pk]),
            },
            "project": job.pk if job else "",
        }
        ctx.update(tpl=tpl, initial=initial, editable=editable, job=job, no_fonts=not family_names(),
                   no_signers=not signers, cert_admin=cperms.is_admin(self.request.user), tpl_locked=locked)
        return ctx


@never_cache
@require_POST
def template_save(request, pk):
    _require_cert_user(request)
    tpl = _template_or_404(request, pk)
    if not cperms.can_edit_template(request.user, tpl):
        return _err("اجازهٔ ویرایش این قالب را ندارید.", 403)
    if cperms.template_is_locked(tpl):
        return _err("این قالب در یک پروژهٔ فعال استفاده می‌شود و قفل است؛ از آن کپی بگیرید یا پروژه را غیرفعال کنید.", 409)
    data = _json_body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")
    allowed = set(cperms.signers_for(request.user).filter(is_active=True).values_list("pk", flat=True)) | tpl.signer_ids
    elements, error = dz.clean_design(data.get("elements", []), family_names(), default_family(), allowed)
    if error:
        return _err(error)
    tpl.design = elements
    tpl.version += 1
    tpl.save(update_fields=["design", "version", "updated_at"])
    _log(request.user, A.UPDATE, tpl, detail=f"طرح قالب ({len(elements)} عنصر)")
    return JsonResponse({"ok": True, "count": len(elements), "elements": elements})


@never_cache
@require_POST
def template_preview(request, pk):
    """پیش‌نمایش واقعی با همان موتور رندر نهایی (طرحِ ذخیره‌نشدهٔ مرورگر)."""
    _require_cert_user(request)
    tpl = _template_or_404(request, pk)
    if not hit("certdesignprev", request.user.pk, 40, 60):
        return _err("تعداد درخواست‌های پیش‌نمایش زیاد است؛ کمی صبر کنید.", 429)
    data = _json_body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")
    elements, error = dz.clean_design(data.get("elements", []), family_names(), default_family(),
                                      set(cperms.signers_for(request.user).values_list("pk", flat=True)) | tpl.signer_ids)
    if error:
        return _err(error)
    job = _designer_job(request, data)
    row = job.rows()[0] if job and job.rows() else None
    values = _sample_values(job, row)
    for v in dz.external_variables(elements):  # متغیرهایی که هنوز ذخیره نشده‌اند یا ستونی با آن نام نیست
        values.setdefault(v, v)
    try:
        bg = services.load_background(tpl)
        assets = services.signer_assets({e.get("signer") for e in elements if e["type"] in ("signature", "stamp")})
    except services.TemplateFileError:
        return _err("فایل تصویر قالب پیدا نشد.", 500)
    token = services.make_token(row.name if row else services.SAMPLE_NAME, job.title if job else tpl.title,
                                services.jalali_str(job.issue_date) if job else "", services.SAMPLE_SERIAL)
    img = rendering.render_certificate(bg, elements, values, make_resolver(), assets,
                                       services.verify_url(token, request), max_width=PREVIEW_WIDTH)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    resp = HttpResponse(buf.getvalue(), content_type="image/jpeg")
    resp["Cache-Control"] = "no-store"
    return resp


# ───────────────────────── امضاکننده‌ها (هر همکار: مال خودش؛ مدیر: همه) ─────────────────────────
class SignerListView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/signer_list.html"
    tab = "signers"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["signers"] = cperms.signers_for(self.request.user)
        return ctx


class SignerFormView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/signer_form.html"
    tab = "signers"

    def get_obj(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(cperms.signers_for(self.request.user), pk=pk) if pk else None

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        obj = self.get_obj()
        ctx.update(form=kwargs.get("form") or SignerForm(instance=obj), obj=obj, is_new=obj is None)
        return ctx

    def post(self, request, *args, **kwargs):
        obj = self.get_obj()
        form = SignerForm(request.POST, request.FILES, instance=obj)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        saved = form.save(commit=False)
        if obj is None:
            saved.created_by = request.user
        saved.save()
        _log(request.user, A.CREATE if obj is None else A.UPDATE, saved, detail="امضاکننده")
        messages.success(request, "امضاکننده ذخیره شد.")
        return redirect("certs:signers")


class SignerDeleteView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/confirm_delete.html"
    tab = "signers"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        obj = get_object_or_404(cperms.signers_for(self.request.user), pk=self.kwargs["pk"])
        used = sum(1 for t in CertTemplate.objects.only("design") if obj.pk in t.signer_ids)
        ctx.update(obj=obj, kind="signer", used=used, back=reverse("certs:signers"))
        return ctx

    def post(self, request, pk):
        obj = get_object_or_404(cperms.signers_for(request.user), pk=pk)
        name = obj.name
        obj.delete()
        _log(request.user, A.PURGE, None, label=name, detail="امضاکننده")
        messages.success(request, f"«{name}» حذف شد.")
        return redirect("certs:signers")
