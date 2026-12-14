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
from .forms import ExcelReplaceForm, JobCreateForm, JobSettingsForm, RowEditForm, SignerForm, StampForm, TemplateForm
from .models import CertProject, CertTemplate, LetterMode, ProjectStatus, Signer, Stamp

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
BASE = "/dashboard/certificates/"
STEP_ORDER = ("data", "template", "publish")
STEP_LABELS = {"excel": "اکسل افراد", "data": "بررسی و یکتایی", "template": "قالب و امضا", "publish": "تأیید و انتشار"}
MANAGE_STATUSES = (ProjectStatus.ACTIVE, ProjectStatus.INACTIVE, ProjectStatus.ARCHIVED)


def _project_urls(project, request):
    path = reverse("certificates:my")
    base = (getattr(settings, "CERT_VERIFY_BASE_URL", "") or "").rstrip("/")
    return {"receipt": services.receipt_url(project.public_slug, request),
            "portal": base + path if base else request.build_absolute_uri(path)}


def _safe_next(request, default):
    """فقط آدرس‌های داخل بخش گواهی (جلوگیری از open redirect)."""
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    return nxt if nxt.startswith(BASE) and not nxt.startswith("//") else default


def _stepper(active, groups=None, project_pk=None):
    """نوار مراحل: [{key,label,n,url,state}]؛ state: done | current | todo | attention."""
    groups = groups or {}
    items = [{"key": "excel", "label": STEP_LABELS["excel"], "n": 1, "url": "",
              "state": "current" if active == "excel" else "done"}]
    order = ("excel",) + STEP_ORDER
    for i, key in enumerate(STEP_ORDER, start=2):
        if key == active:
            state = "current"
        elif order.index(key) < order.index(active):
            state = "attention" if groups.get(key if key != "publish" else "issue") else "done"
        else:
            state = "todo"
        items.append({"key": key, "label": STEP_LABELS[key], "n": i, "state": state,
                      "url": reverse("certs:step", args=[project_pk, key]) if project_pk else ""})
    return items


def _current_step(job):
    g = job.blocker_groups()
    if g["data"]:
        return "data"
    if g["template"]:
        return "template"
    return "publish"


class HomeView(CertMixin, TemplateView):
    """فهرست پروژه‌ها. همکار فقط پروژه‌های خودش را می‌بیند؛ مدیر همه را (با فیلتر مالک)."""

    template_name = "certificates/dashboard/home.html"

    def _form(self, data=None, files=None):
        return JobCreateForm(data, files, templates=cperms.templates_for(self.request.user).filter(is_active=True))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["form"] = kwargs.get("form") or self._form()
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
        """سازگار با ساخت مستقیم (فرم قدیمی)؛ رابط جدید از صفحهٔ «پروژهٔ جدید» استفاده می‌کند."""
        form = self._form(request.POST, request.FILES)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        columns, rows, sheet = form.parsed
        job = services.Job.create(request.user, form.cleaned_data.get("template"), form.cleaned_data["title"].strip(),
                                  columns, rows, sheet, form.cleaned_data["description"].strip())
        _log(request.user, A.CREATE, job.project, detail=f"ساخت پروژهٔ گواهی ({len(rows)} فرد)")
        messages.success(request, f"فایل خوانده شد: {len(rows)} ردیف و {len(columns)} ستون.")
        return redirect("certs:project", pk=job.pk)


class ProjectNewView(CertMixin, TemplateView):
    """مرحلهٔ ۱: عنوان + فایل اکسل. قالب بعد از بررسی داده‌ها انتخاب می‌شود."""

    template_name = "certificates/dashboard/step_excel.html"

    def _form(self, data=None, files=None):
        form = JobCreateForm(data, files, templates=CertTemplate.objects.none())
        form.fields.pop("template")
        return form

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(form=kwargs.get("form") or self._form(), max_rows=settings.CERT_MAX_ROWS,
                   stepper=_stepper("excel"), step="excel")
        return ctx

    def post(self, request, *args, **kwargs):
        form = self._form(request.POST, request.FILES)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        columns, rows, sheet = form.parsed
        job = services.Job.create(request.user, None, form.cleaned_data["title"].strip(), columns, rows, sheet,
                                  form.cleaned_data["description"].strip())
        _log(request.user, A.CREATE, job.project, detail=f"ساخت پروژهٔ گواهی ({len(rows)} فرد)")
        messages.success(request, f"فایل خوانده شد: {len(rows)} ردیف و {len(columns)} ستون. اکنون اطلاعات را بررسی کنید.")
        return redirect("certs:step", pk=job.pk, step="data")


def _job_context(request, job):
    """شمارنده‌ها و موانع مشترک بین مراحل و صفحهٔ مدیریت پروژه."""
    project, tpl = job.project, job.template
    job.refresh_status()
    rows = job.rows()
    groups = job.blocker_groups()
    return {
        "detail_names": detail_field_names(project),
        "job": job, "project": project, "tpl": tpl, "rows_all": rows, "total": len(rows),
        "n_err": sum(1 for r in rows if r.has_error and not r.skipped),
        "n_skip": sum(1 for r in rows if r.skipped),
        "n_ok": sum(1 for r in rows if r.included),
        "n_warn": sum(1 for r in rows if r.included and r.problems),
        "n_issued": sum(1 for r in rows if r.issued),
        "n_revoked": sum(1 for r in rows if r.cert_status == "revoked"),
        "groups": groups, "blockers": groups["data"] + groups["template"] + groups["issue"],
        "locked": project.is_locked, "columns": job.columns, "urls": _project_urls(project, request),
        "tpl_locked": bool(tpl and cperms.template_is_locked(tpl)),
        "can_replace": not project.certificates.exists(),
    }


def _rows_page(request, rows):
    flt, q = request.GET.get("f", ""), request.GET.get("q", "").strip()
    shown = rows
    if flt == "error":
        shown = [r for r in shown if r.has_error and not r.skipped]
    elif flt == "skipped":
        shown = [r for r in shown if r.skipped]
    elif flt == "warn":
        shown = [r for r in shown if r.problems and not r.has_error]
    elif flt == "dup":
        shown = [r for r in shown if any(p.get("k") in ("dup_nat", "dup_per") for p in r.problems)]
    elif flt == "revoked":
        shown = [r for r in shown if r.cert_status == "revoked"]
    if q:
        ql = dz.norm_name(q)
        shown = [r for r in shown if ql in dz.norm_name(r.name) or ql in dz.norm_name(" ".join(r.data.values()))
                 or ql in dz.norm_name(r.serial)]
    return flt, q, Paginator(shown, ROWS_PER_PAGE).get_page(request.GET.get("page"))


def _preview_ctx(request, job, rows):
    pv = None
    try:
        pv = job.row(int(request.GET.get("row", "")))
    except ValueError:
        pass
    if pv is None:
        pv = next((r for r in rows if r.included), rows[0] if rows else None)
    return {"pv": pv, "pv_letter": services.letter_value(job, pv) if pv else "",
            "prev_r": job.row(pv.n - 1) if pv else None, "next_r": job.row(pv.n + 1) if pv else None}


# فیلدهای اطلاعات دوره (توصیفی): در مرحلهٔ انتشار و در صفحهٔ مدیریتِ پروژهٔ فعال هم قابل‌ویرایش‌اند.
DETAIL_FIELDS = ("issuer_kind", "instructor_name", "executed_from", "executed_to", "edu_level", "course_scope",
                 "appreciation_type", "is_listed")
DETAIL_DATE_FIELDS = ("executed_from", "executed_to")


def detail_field_names(project):
    """فیلدهایی از اطلاعات دوره که برای این نوع (گواهی/تقدیرنامه) نشان داده می‌شود؛ ترتیب = ترتیب نمایش."""
    if project.is_appreciation:
        return ("issuer_kind", "executed_from", "executed_to", "edu_level", "appreciation_type", "is_listed")
    return ("issuer_kind", "instructor_name", "executed_from", "executed_to", "edu_level", "course_scope", "is_listed")


def _details(cd):
    """مقدارهای اطلاعات دوره از فرم تاییدشده برای ذخیره در پروژه."""
    return {f: cd[f] for f in DETAIL_FIELDS}


def _settings_initial(job):
    p = job.project
    return {"title": job.title, "description": p.description, "issuer_name": p.issuer_name, "issue_date": p.issue_date,
            **{f: getattr(p, f) for f in DETAIL_FIELDS},
            "name_pattern": job.name_pattern,
            "letter_mode": p.letter_mode, "letter_number": p.letter_number, "letter_serial": p.letter_serial,
            "letter_serial_increment": p.letter_serial_increment,
            "national_col": p.national_col, "personnel_col": p.personnel_col, "lookup_mode": p.lookup_mode,
            "ignore_warnings": p.ignore_warnings}


class ProjectView(CertMixin, TemplateView):
    """پروژهٔ در حال راه‌اندازی → به مرحلهٔ جاری وزارد می‌شود؛ پروژهٔ فعال/غیرفعال/بایگانی → صفحهٔ مدیریت."""

    template_name = "certificates/dashboard/project.html"

    def get(self, request, *args, **kwargs):
        job = _job_or_404(request, kwargs["pk"])
        job.refresh_status()
        if job.project.status not in MANAGE_STATUSES:
            return redirect("certs:step", pk=job.pk, step=_current_step(job))
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        job = _job_or_404(self.request, self.kwargs["pk"])
        ctx.update(_job_context(self.request, job))
        flt, q, page = _rows_page(self.request, ctx["rows_all"])
        since = timezone.now() - timedelta(days=30)
        stats = dict(job.project.access_logs.filter(created_at__gte=since).values_list("kind").annotate(c=Count("id")))
        included = [r for r in ctx["rows_all"] if r.included]
        size = int(getattr(settings, "CERT_DOWNLOAD_CHUNK", 100))
        parts = [{"n": i + 1, "a": a + 1, "b": b} for i, (a, b) in enumerate(services.chunk_ranges(len(included), size))]
        ctx.update(_preview_ctx(self.request, job, ctx["rows_all"]))
        ctx.update(rows=page.object_list, page_obj=page, flt=flt, q=q, stats=stats, parts=parts,
                   sample_cols=job.columns[:4], statuses=ProjectStatus, manage=True,
                   form=kwargs.get("form") or JobSettingsForm(columns=job.columns, initial=_settings_initial(job)))
        return ctx


class StepView(CertMixin, TemplateView):
    """مراحل ۲ تا ۴ ساخت پروژه: data (بررسی و یکتایی)، template (قالب و امضا)، publish (تأیید و انتشار)."""

    TEMPLATES = {"data": "step_data.html", "template": "step_template.html", "publish": "step_publish.html"}

    def get_template_names(self):
        return ["certificates/dashboard/" + self.TEMPLATES[self.kwargs["step"]]]

    def get(self, request, *args, **kwargs):
        if kwargs["step"] not in self.TEMPLATES:
            raise Http404
        job = _job_or_404(request, kwargs["pk"])
        if job.project.status in MANAGE_STATUSES:
            return redirect("certs:project", pk=job.pk)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        step = self.kwargs["step"]
        job = _job_or_404(self.request, self.kwargs["pk"])
        ctx.update(_job_context(self.request, job))
        rows = ctx["rows_all"]
        ctx.update(step=step, stepper=_stepper(step, ctx["groups"], job.pk))
        if step == "data":
            flt, q, page = _rows_page(self.request, rows)
            u = job.uniqueness_summary()
            nat_col = job.project.national_col if job.project.national_col in job.columns else ""
            per_col = job.project.personnel_col if job.project.personnel_col in job.columns else ""
            ctx.update(rows=page.object_list, page_obj=page, flt=flt, q=q, sample_cols=job.columns[:4], uniq=u,
                       n_dup=u.get("dup_nat", 0) + u.get("dup_per", 0), nat_col=nat_col, per_col=per_col,
                       form=JobSettingsForm(columns=job.columns, initial=_settings_initial(job)),
                       replace_form=ExcelReplaceForm(), manage=False)
        elif step == "template":
            tpls = list(cperms.templates_for(self.request.user).filter(is_active=True).select_related("created_by"))
            for t in tpls:
                t.editable = cperms.can_edit_template(self.request.user, t)
                t.is_current = ctx["tpl"] is not None and t.pk == ctx["tpl"].pk
            tpls.sort(key=lambda t: not t.is_current)   # قالب انتخاب‌شده اول می‌آید (مرتب‌سازی پایدار)
            mapping = job.mapping_state()
            for i, m in enumerate(mapping):
                m["i"] = i
            signer_ids = ctx["tpl"].signer_ids if ctx["tpl"] else set()
            stamp_ids = ctx["tpl"].stamp_ids if ctx["tpl"] else set()
            ctx.update(templates=tpls, mapping=mapping,
                       tpl_signers=list(cperms.signers_for(self.request.user).filter(pk__in=signer_ids)) if signer_ids else [],
                       tpl_stamps=list(cperms.stamps_for(self.request.user).filter(pk__in=stamp_ids)) if stamp_ids else [],
                       n_signers=cperms.signers_for(self.request.user).filter(is_active=True).count(),
                       n_stamps=cperms.stamps_for(self.request.user).filter(is_active=True).count())
        else:
            ctx.update(_preview_ctx(self.request, job, rows))
            ctx.update(form=JobSettingsForm(columns=job.columns, initial=_settings_initial(job)),
                       mapping=job.mapping_state())
        if step in ("template", "publish"):     # شمارهٔ نامه فقط نمایش داده می‌شود؛ ویرایشش در طراح است
            ctx.update(uses_letter=job.uses_letter, letter_ok=job.letter_configured, letter_summary=job.letter_summary())
        return ctx


def _lock_guard(request, job):
    if job.project.is_locked:
        messages.error(request, "پروژه فعال است و قفل شده؛ برای تغییر ابتدا آن را غیرفعال کنید.")
        return redirect("certs:project", pk=job.pk)
    return None


def _back(request, job, default_step=None):
    default = reverse("certs:step", args=[job.pk, default_step]) if default_step else reverse("certs:project", args=[job.pk])
    return redirect(_safe_next(request, default))


# فیلدهایی که هر مرحله می‌تواند عوض کند؛ بقیهٔ فیلدها همان مقدار فعلی می‌مانند.
STEP_FIELDS = {
    "data": ("national_col", "personnel_col", "lookup_mode", "name_pattern", "ignore_warnings"),
    "template": (),
    # شمارهٔ نامه در این مرحله پرسیده نمی‌شود؛ فقط در طراح قالب (کشوی «شماره») تنظیم می‌شود.
    "publish": ("title", "description", "issuer_name", "issue_date", *DETAIL_FIELDS),
    "manage": ("title", "description", "issuer_name", "lookup_mode", *DETAIL_FIELDS),
}


CHECKBOX_FIELDS = ("ignore_warnings", "letter_serial_increment", "is_listed")


def _step_post_data(job, post, step):
    """مقدار فعلی پروژه + فقط فیلدهای همین مرحله از فرم ارسالی (مراحل فقط بخش خودشان را عوض می‌کنند)."""
    base = {k: ("" if v is None else v) for k, v in _settings_initial(job).items()}
    for f in ("issue_date", *DETAIL_DATE_FIELDS):
        if base.get(f):
            base[f] = base[f].isoformat()
    for f in CHECKBOX_FIELDS:                 # تیک‌ها: خاموش = اصلاً در فرم نیست
        if not base.get(f):
            base.pop(f, None)
    for f in STEP_FIELDS[step]:
        if f in CHECKBOX_FIELDS:
            base.pop(f, None)
            if post.get(f):
                base[f] = "on"
        elif f in post:
            base[f] = post.get(f)
    return base


@never_cache
@require_POST
def project_settings(request, pk):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    step = request.POST.get("step", "")
    if step in STEP_FIELDS:
        form = JobSettingsForm(_step_post_data(job, request.POST, step), columns=job.columns)
    else:
        step = ""
        data = request.POST.copy()
        if "is_listed" not in data and job.project.is_listed:      # فرم قدیمیِ بدون این تیک، وضعیت فعلی را عوض نکند
            data["is_listed"] = "on"
        form = JobSettingsForm(data, columns=job.columns)
    if not form.is_valid():
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        return _back(request, job, step if step in STEP_ORDER else None)
    cd = form.cleaned_data
    if job.project.is_locked:   # پروژهٔ فعال: فقط اطلاعات توصیفی و روش دریافت
        job.update(title=cd["title"].strip(), description=cd["description"].strip(),
                   issuer_name=cd["issuer_name"].strip(), lookup_mode=cd["lookup_mode"], **_details(cd))
        messages.success(request, "اطلاعات پروژه ذخیره شد. (تنظیمات صدور تا زمانی که پروژه فعال است قفل می‌ماند.)")
        return _back(request, job)
    chosen = job.project.column_map or {}
    if step in ("", "template"):          # تطبیق متغیر ← ستون فقط در مرحلهٔ قالب (یا فرم قدیمی) عوض می‌شود
        cols = set(job.columns)
        chosen = {}
        for i in range(len(job.mapping_state())):
            var, col = request.POST.get(f"var_{i}", ""), request.POST.get(f"col_{i}", "")
            if var and col in cols:
                chosen[var] = col
    job.update(
        title=cd["title"].strip(), description=cd["description"].strip(), issuer_name=cd["issuer_name"].strip(),
        issue_date=cd["issue_date"], letter_mode=cd["letter_mode"], letter_number=cd["letter_number"],
        letter_serial=cd["letter_serial"], letter_serial_increment=cd["letter_serial_increment"],
        name_pattern=cd["name_pattern"].strip(), column_map=chosen, national_col=cd["national_col"],
        personnel_col=cd["personnel_col"], lookup_mode=cd["lookup_mode"], ignore_warnings=cd["ignore_warnings"],
        **_details(cd))
    _log(request.user, A.UPDATE, job.project, detail="تنظیمات پروژهٔ گواهی")
    messages.success(request, "ذخیره شد و ردیف‌ها دوباره بررسی شد." if step in ("", "data") else "ذخیره شد.")
    return _back(request, job, step if step in STEP_ORDER else None)


@never_cache
@require_POST
def project_template(request, pk):
    """انتخاب قالب برای پروژه (مرحلهٔ ۳). تطبیق قبلی ستون‌ها پاک می‌شود چون متغیرهای قالب عوض می‌شود."""
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    if (r := _lock_guard(request, job)) is not None:
        return r
    try:
        tpl_pk = int(request.POST.get("template", ""))
    except ValueError:
        raise Http404 from None
    tpl = get_object_or_404(cperms.templates_for(request.user).filter(is_active=True), pk=tpl_pk)
    if job.template is None or job.template.pk != tpl.pk:
        job.update(template=tpl, column_map={})
        _log(request.user, A.UPDATE, job.project, detail=f"انتخاب قالب «{tpl.title}»")
    messages.success(request, f"قالب «{tpl.title}» برای این پروژه انتخاب شد.")
    return redirect("certs:step", pk=job.pk, step="template")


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
        return redirect("certs:step", pk=job.pk, step="data")
    columns, rows, sheet = form.parsed
    job.replace_rows(columns, rows, sheet)
    _log(request.user, A.UPDATE, job.project, detail=f"جایگزینی فهرست افراد ({len(rows)} ردیف)")
    messages.success(request, f"فایل جدید خوانده شد: {len(rows)} ردیف. اطلاعات را دوباره بررسی کنید.")
    return redirect("certs:step", pk=job.pk, step="data")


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
            return _back(request, job)
    else:
        form = RowEditForm(columns=job.columns, initial_data=row.data)
    from django.shortcuts import render

    return render(request, "certificates/dashboard/row_form.html", {
        "job": job, "project": job.project, "row": row, "form": form, "tab": "make", "cert_admin": cperms.is_admin(request.user),
        "back": _safe_next(request, reverse("certs:project", args=[job.pk]))})


@never_cache
@require_POST
def project_activate(request, pk):
    _require_cert_user(request)
    job = _job_or_404(request, pk)
    if job.project.status == ProjectStatus.ACTIVE:
        return redirect("certs:project", pk=job.pk)
    if request.POST.get("step") == "publish":      # دکمهٔ «فعال‌سازی» همان فرم تنظیمات صدور: اول ذخیره، بعد فعال‌سازی
        form = JobSettingsForm(_step_post_data(job, request.POST, "publish"), columns=job.columns)
        if not form.is_valid():
            messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
            return redirect("certs:step", pk=job.pk, step="publish")
        cd = form.cleaned_data
        job.update(title=cd["title"].strip(), description=cd["description"].strip(), issuer_name=cd["issuer_name"].strip(),
                   issue_date=cd["issue_date"], letter_mode=cd["letter_mode"], letter_number=cd["letter_number"],
                   letter_serial=cd["letter_serial"], letter_serial_increment=cd["letter_serial_increment"],
                   **_details(cd))
    try:
        n = services.activate(job)
    except services.ActivationError as exc:
        messages.error(request, str(exc))
        return redirect("certs:step", pk=job.pk, step="publish") if request.POST.get("step") == "publish" else redirect("certs:project", pk=job.pk)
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
        locked_ids = set(CertProject.objects.filter(status=ProjectStatus.ACTIVE, template__in=items)
                         .values_list("template_id", flat=True))
        for t in items:
            t.owned = cperms.can_edit_template(self.request.user, t)
            t.locked = t.pk in locked_ids
            t.editable = t.owned and not t.locked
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
        ctx.update(form=kwargs.get("form") or TemplateForm(instance=obj), obj=obj, is_new=obj is None,
                   job=_designer_job(self.request))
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
        job = _designer_job(request)
        qs = f"?project={job.pk}" if job else ""
        if obj is None:
            if job is not None and not job.project.is_locked:   # ساخت قالب از داخل مراحل پروژه: خودکار به پروژه وصل می‌شود
                job.update(template=saved, column_map={})
            messages.success(request, "قالب ساخته شد؛ حالا متن‌ها، امضا و QR را روی آن بچینید.")
            return redirect(reverse("certs:template_design", args=[saved.pk]) + qs)
        messages.success(request, "قالب ذخیره شد.")
        return redirect(reverse("certs:step", args=[job.pk, "template"]) if job else reverse("certs:templates"))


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


def _blank_background(width, height):
    """پس‌زمینهٔ سفید هم‌اندازهٔ قالب اصلی (وقتی کاربر «تصویر زمینه» را کپی نمی‌کند)."""
    from PIL import Image
    w, h = max(int(width or 0), 200), max(int(height or 0), 200)
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "#ffffff").save(buf, format="PNG", optimize=True)
    return ContentFile(buf.getvalue(), name="blank.png")


@never_cache
@require_POST
def template_duplicate(request, pk):
    """کپی قالب با انتخاب موارد: تصویر زمینه، امضا (و مهر)، QR، متن ثابت.
    فرم گزینه‌ها با فیلد opts=1 می‌آید؛ بدون آن (درخواست ساده) همه‌چیز کپی می‌شود.
    اگر از داخل یک پروژه (project=) آمده و پروژه قفل نیست، کپی خودکار به همان پروژه وصل می‌شود."""
    _require_cert_user(request)
    src = _template_or_404(request, pk)
    has_opts = request.POST.get("opts") == "1"

    def want(name):
        return (not has_opts) or request.POST.get(name) == "1"

    if want("keep_bg"):
        with src.background.open("rb") as fh:
            content = ContentFile(fh.read(), name="copy.png" if src.background.name.endswith(".png") else "copy.jpg")
    else:
        content = _blank_background(src.width_px, src.height_px)
    elements = (dz.copy_design(src.design, text=want("keep_text"), sign=want("keep_sign"), qr=want("keep_qr"))
                if has_opts else [dict(el) for el in (src.design or [])])   # بدون فرم گزینه‌ها: کپی کامل مثل قبل
    copy = CertTemplate(title=f"{src.title} (کپی)"[:150], kind=src.kind, width_px=src.width_px, height_px=src.height_px,
                        design=elements, created_by=request.user, is_active=True)
    copy.background.save(content.name, content, save=False)
    copy.save()
    _log(request.user, A.CREATE, copy, detail=f"کپی از «{src.title}»")
    job = _designer_job(request)
    if job is not None and not job.project.is_locked:
        job.update(template=copy, column_map={})
    messages.success(request, "قالب کپی شد و برای این پروژه انتخاب شد؛ می‌توانید آزادانه ویرایشش کنید." if job is not None and not job.project.is_locked
                     else "قالب کپی شد؛ می‌توانید آزادانه ویرایشش کنید.")
    qs = f"?project={job.pk}" if job else ""
    return redirect(reverse("certs:template_design", args=[copy.pk]) + qs)


@never_cache
@require_POST
def template_ready(request, pk):
    """افزودن به «قالب‌های آماده»: نسخهٔ مستقلی از قالب با فقط ثابت‌ها (بدون کادرهای وصل‌شده به اکسل)."""
    _require_cert_user(request)
    src = _template_or_404(request, pk)
    if not cperms.can_edit_template(request.user, src):
        raise PermissionDenied
    job = _designer_job(request)
    back = redirect("certs:step", pk=job.pk, step="template") if job else redirect("certs:templates")
    if src.is_ready:
        messages.info(request, "این قالب از قبل جزو قالب‌های آماده است.")
        return back
    with src.background.open("rb") as fh:
        content = ContentFile(fh.read(), name="ready.png" if src.background.name.endswith(".png") else "ready.jpg")
    copy = CertTemplate(title=f"{src.title} (آماده)"[:150], kind=src.kind, width_px=src.width_px, height_px=src.height_px,
                        design=dz.strip_excel_elements(src.design), created_by=request.user, is_active=True, is_ready=True)
    copy.background.save(content.name, content, save=False)
    copy.save()
    _log(request.user, A.CREATE, copy, detail=f"قالب آماده از «{src.title}»")
    messages.success(request, "به قالب‌های آماده اضافه شد (متغیرهای اکسل در آن نمایش داده نمی‌شوند؛ شماره و تاریخ می‌مانند).")
    return back


# ───────────────────────── طراح قالب ─────────────────────────
def _sample_values(job=None, row=None):
    """مقدارهای نمایشی طراح: ردیف واقعی (اگر کاری انتخاب شده) وگرنه خودِ نام متغیرها."""
    if job is not None and row is not None:
        v = job.values_for(row.data)
        v.update(services.row_builtin_values(job, row))
        return v
    return {services.B_SERIAL: services.sample_serial(), services.B_DATE: services.jalali_str(__import__("datetime").date.today()),
            services.B_TITLE: "عنوان دورهٔ آموزشی", services.B_LETTER: "۱۲۳/۴۵۶"}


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
        can_edit = cperms.can_edit_template(self.request.user, tpl)
        editable = can_edit and not locked
        samples = {k: rendering.clean_value(v) for k, v in _sample_values(job, row).items()}
        signers = [{"id": s.pk, "name": s.name, "title": s.title, "img": s.signature.url if s.signature else ""}
                   for s in cperms.own_signers_for(self.request.user).filter(Q(is_active=True) | Q(pk__in=tpl.signer_ids))]
        stamps = [{"id": m.pk, "name": m.name, "img": m.image.url if m.image else ""}
                  for m in cperms.own_stamps_for(self.request.user).filter(Q(is_active=True) | Q(pk__in=tpl.stamp_ids))]
        initial = {
            "bg": {"url": tpl.background.url, "w": tpl.width_px, "h": tpl.height_px},
            "elements": tpl.design or [],
            "fonts": list_fonts(), "defaultFont": default_family(),
            "builtin": [{"name": k, "hint": v} for k, v in dz.BUILTIN_VARIABLES.items()],
            "columns": job.columns if job else [],
            "samples": samples, "signers": signers, "stamps": stamps, "readonly": not editable,
            "urls": {
                "save": reverse("certs:template_save", args=[tpl.pk]),
                "preview": reverse("certs:template_preview", args=[tpl.pk]),
                "list": reverse("certs:templates"),
                "stamps": reverse("certs:stamps"),
                "signers": reverse("certs:signers"),
            },
            "project": job.pk if job else "",
            "letter": {"mode": job.project.letter_mode, "value": job.project.letter_number, "serial": job.project.letter_serial,
                       "increment": job.project.letter_serial_increment} if job else None,
            "issue_date": job.issue_date.isoformat() if job and job.issue_date else "",
            "ready_url": reverse("certs:template_ready", args=[tpl.pk]),
            "is_ready": bool(tpl.is_ready),
        }
        ctx.update(tpl=tpl, initial=initial, editable=editable, job=job, no_fonts=not family_names(),
                   no_signers=not signers, no_stamps=not stamps, cert_admin=cperms.is_admin(self.request.user), tpl_locked=locked,
                   can_edit=can_edit, tpl_orphan=tpl.created_by_id is None)
        return ctx


def _parse_iso_date(s):
    import datetime
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _save_designer_project_fields(request, data):
    """شمارهٔ نامه و تاریخ صدور در کشوهای طراح، مقدار خود پروژه‌اند (همان فیلدهای مرحلهٔ «تأیید و انتشار»).
    فقط وقتی طراح از مسیر یک پروژه باز شده و پروژه قفل نیست ذخیره می‌شود؛ طراح مستقل فقط نمونه نشان می‌دهد."""
    try:
        job = _designer_job(request, data)
    except Exception:  # پروژهٔ نامعتبر/دیگران: چیزی ذخیره نمی‌شود
        return
    if job is None or job.project.is_locked:
        return
    changes = {}
    letter = data.get("letter")
    if isinstance(letter, dict):
        mode = letter.get("mode")
        if mode in LetterMode.values:
            value = " ".join(str(letter.get("value", "")).split())[:60]
            if mode == LetterMode.COLUMN and value not in job.columns:
                value = ""
            changes.update(letter_mode=mode, letter_number=value)
            if mode == LetterMode.FIXED:
                changes.update(letter_serial=services.clean_letter_serial(letter.get("serial")),
                               letter_serial_increment=bool(letter.get("increment")))
    d = _parse_iso_date(data.get("issue_date"))
    if d:
        changes["issue_date"] = d
    if changes:
        job.update(**changes)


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
    allowed_stamps = set(cperms.stamps_for(request.user).filter(is_active=True).values_list("pk", flat=True)) | tpl.stamp_ids
    elements, error = dz.clean_design(data.get("elements", []), family_names(), default_family(), allowed, allowed_stamps)
    if error:
        return _err(error)
    tpl.design = elements
    tpl.version += 1
    tpl.save(update_fields=["design", "version", "updated_at"])
    _save_designer_project_fields(request, data)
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
                                      set(cperms.signers_for(request.user).values_list("pk", flat=True)) | tpl.signer_ids,
                                      set(cperms.stamps_for(request.user).values_list("pk", flat=True)) | tpl.stamp_ids)
    if error:
        return _err(error)
    job = _designer_job(request, data)
    row = job.rows()[0] if job and job.rows() else None
    values = _sample_values(job, row)
    letter = data.get("letter") if isinstance(data.get("letter"), dict) else None
    if letter:
        mode, val = letter.get("mode"), " ".join(str(letter.get("value", "")).split())[:60]
        if mode == LetterMode.FIXED:   # نمونه: اولین شماره/سریال (با افزایش، گواهی‌های بعدی ۲۲، ۲۳، … می‌شوند)
            values[services.B_LETTER] = services.letter_text(val, services.clean_letter_serial(letter.get("serial")))
        elif mode == LetterMode.COLUMN and row is not None and val in (job.columns if job else []):
            values[services.B_LETTER] = str(row.data.get(val, "")).strip()
        elif mode == LetterMode.SERIAL:
            values[services.B_LETTER] = values.get(services.B_SERIAL, services.sample_serial())
    pd = _parse_iso_date(data.get("issue_date"))
    if pd:
        values[services.B_DATE] = services.jalali_str(pd)
    for v in dz.external_variables(elements):  # متغیرهایی که هنوز ذخیره نشده‌اند یا ستونی با آن نام نیست
        values.setdefault(v, v)
    try:
        bg = services.load_background(tpl)
        assets = services.signer_assets({e.get("signer") for e in elements if e["type"] == "signature"})
        stamps = services.stamp_assets({e.get("stamp") for e in elements if e["type"] == "stamp"})
    except services.TemplateFileError:
        return _err("فایل تصویر قالب پیدا نشد.", 500)
    token = services.make_token(row.name if row else services.SAMPLE_NAME, job.title if job else tpl.title,
                                services.jalali_str(job.issue_date) if job else "", services.sample_serial())
    img = rendering.render_certificate(bg, elements, values, make_resolver(), assets,
                                       services.verify_url(token, request), max_width=PREVIEW_WIDTH, stamps=stamps)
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
        ctx.update(form=kwargs.get("form") or SignerForm(instance=obj), obj=obj, is_new=obj is None,
                   back=_safe_next(self.request, reverse("certs:signers")))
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
        return redirect(_safe_next(request, reverse("certs:signers")))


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


# ───────────────────────── مهر و نشان (هر همکار: مال خودش؛ مدیر: همه) ─────────────────────────
class StampListView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/stamp_list.html"
    tab = "stamps"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["stamps"] = cperms.stamps_for(self.request.user).select_related("created_by")
        return ctx


class StampFormView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/stamp_form.html"
    tab = "stamps"

    def get_obj(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(cperms.stamps_for(self.request.user), pk=pk) if pk else None

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        obj = self.get_obj()
        ctx.update(form=kwargs.get("form") or StampForm(instance=obj), obj=obj, is_new=obj is None,
                   back=_safe_next(self.request, reverse("certs:stamps")))
        return ctx

    def post(self, request, *args, **kwargs):
        obj = self.get_obj()
        form = StampForm(request.POST, request.FILES, instance=obj)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        saved = form.save(commit=False)
        if obj is None:
            saved.created_by = request.user
        saved.save()
        _log(request.user, A.CREATE if obj is None else A.UPDATE, saved, detail="مهر و نشان")
        messages.success(request, "مهر و نشان ذخیره شد.")
        return redirect(_safe_next(request, reverse("certs:stamps")))


class StampDeleteView(CertMixin, TemplateView):
    template_name = "certificates/dashboard/confirm_delete.html"
    tab = "stamps"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        obj = get_object_or_404(cperms.stamps_for(self.request.user), pk=self.kwargs["pk"])
        used = sum(1 for t in CertTemplate.objects.only("design") if obj.pk in t.stamp_ids)
        ctx.update(obj=obj, kind="stamp", used=used, back=reverse("certs:stamps"))
        return ctx

    def post(self, request, pk):
        obj = get_object_or_404(cperms.stamps_for(request.user), pk=pk)
        name = obj.name
        obj.delete()
        _log(request.user, A.PURGE, None, label=name, detail="مهر و نشان")
        messages.success(request, f"«{name}» حذف شد.")
        return redirect("certs:stamps")
