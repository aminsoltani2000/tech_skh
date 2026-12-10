"""
صفحه‌های عمومی (بدون ورود):

* /certificates/get/<slug>/   دریافت گواهی توسط خود فرد با کد ملی یا شمارهٔ پرسنلی (با محدودیت تعداد تلاش)
* /certificates/verify/<id>/  استعلام اصالت با QR؛ وضعیت (معتبر/باطل) از دیتابیس خوانده می‌شود
  فقط اطلاعات محدود نمایش داده می‌شود؛ هرگز کد ملی، شمارهٔ پرسنلی یا موبایل.
"""
import io
import re
import time

from django.core.cache import cache
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.ratelimit import client_ip, hit

from . import excel, services
from .models import AccessKind, Certificate, CertAccessLog, CertProject, CertStatus, Participant, ProjectStatus

VERIFY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,40}$")
FAIL_LIMIT, FAIL_WINDOW = 6, 15 * 60          # پس از ۶ جست‌وجوی ناموفق در ۱۵ دقیقه، قفل موقت
SESSION_TTL = 15 * 60                         # دسترسی به دانلود پس از یافتن گواهی: ۱۵ دقیقه


def _noindex(response):
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cache-Control"] = "private, no-store"
    return response


def _log(project, kind):
    try:
        CertAccessLog.objects.create(project=project, kind=kind)
    except Exception:  # noqa: BLE001 — آمار نباید جلوی سرویس را بگیرد
        pass


# ───────────────────────── استعلام QR ─────────────────────────
@never_cache
def verify(request, token):
    if not hit("certverify", client_ip(request), 60, 600):
        return render(request, "429.html", status=429)
    data, status = None, 404
    if len(token) <= 900:
        if token == services.PREVIEW_TOKEN:
            data, status = {"kind": "preview"}, 200
        elif "." in token:                       # لینک امضاشدهٔ قدیمی (HMAC)
            legacy = services.parse_token(token)
            if legacy:
                data, status = {"kind": "legacy", **legacy}, 200
        elif VERIFY_ID_RE.match(token):
            cert = (Certificate.objects.select_related("project", "participant").filter(verify_id=token).first())
            if cert is not None:
                p = cert.project
                data, status = {
                    "kind": "db", "name": cert.participant.name, "title": p.title, "issuer": p.issuer_name,
                    "date": services.jalali_str(p.issue_date), "serial": cert.serial,
                    "valid": cert.status == CertStatus.VALID, "reason": cert.revoke_reason,
                }, 200
                _log(p, AccessKind.VERIFY)
    response = render(request, "certificates/public/verify.html", {
        "data": data, "seo": {"title": "استعلام گواهی", "robots": "noindex,nofollow"}}, status=status)
    return _noindex(response)


# ───────────────────────── دریافت گواهی توسط فرد ─────────────────────────
def _project(slug):
    if not slug or len(slug) > 24:
        return None
    return CertProject.objects.select_related("template").filter(public_slug=slug).first()


def _fail_key(slug, request):
    return f"certfail:{slug}:{client_ip(request)}"


def _locked(slug, request):
    return cache.get(_fail_key(slug, request), 0) >= FAIL_LIMIT


def _count_fail(slug, request):
    key = _fail_key(slug, request)
    cache.add(key, 0, FAIL_WINDOW)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, FAIL_WINDOW)


def _find_certificate(project, raw):
    """→ Certificate | None. فقط وقتی دقیقاً یک فرد منطبق باشد (ابهام = نیافتن، برای ایمنی)."""
    key = excel.lookup_key(raw)
    if len(key) < 4:
        return None
    mode = project.lookup_mode
    q = Q()
    if mode in ("either", "national"):
        q |= Q(national_key=key)
    if mode in ("either", "personnel"):
        q |= Q(personnel_key=key)
    parts = list(Participant.objects.filter(q, project=project, skipped=False, certificate__isnull=False)
                 .select_related("certificate")[:2])
    return parts[0].certificate if len(parts) == 1 else None


@never_cache
@require_http_methods(["GET", "POST"])
def receipt(request, slug):
    project = _project(slug)
    if project is None:
        raise Http404
    ctx = {"project": project, "seo": {"title": f"دریافت گواهی — {project.title}", "robots": "noindex,nofollow"},
           "mode": project.lookup_mode, "active": project.status == ProjectStatus.ACTIVE}
    if not ctx["active"]:
        return _noindex(render(request, "certificates/public/receipt.html", ctx))
    if request.method == "POST":
        if not hit("certlookup", client_ip(request), 20, 600):
            return render(request, "429.html", status=429)
        if _locked(slug, request):
            ctx["error"] = "تعداد تلاش‌های ناموفق زیاد بوده است؛ ۱۵ دقیقه دیگر دوباره امتحان کنید."
            return _noindex(render(request, "certificates/public/receipt.html", ctx, status=429))
        cert = _find_certificate(project, request.POST.get("code", "")[:64])
        if cert is None:
            _count_fail(slug, request)
            _log(project, AccessKind.RECEIPT_FAIL)
            ctx["error"] = "گواهی‌ای با این مشخصات پیدا نشد. اطلاعات را بررسی کنید یا با برگزارکنندهٔ دوره تماس بگیرید."
            return _noindex(render(request, "certificates/public/receipt.html", ctx))
        request.session["cert_dl"] = {"slug": slug, "cid": cert.pk, "t": int(time.time())}
        _log(project, AccessKind.RECEIPT_OK)
        return redirect("certificates:receipt_result", slug=slug)
    return _noindex(render(request, "certificates/public/receipt.html", ctx))


def _session_cert(request, slug):
    """گواهیِ تازه‌یافت‌شدهٔ همین مرورگر (بدون نگه‌داشتن کد ملی در نشست)."""
    info = request.session.get("cert_dl")
    if not info or info.get("slug") != slug or time.time() - info.get("t", 0) > SESSION_TTL:
        return None, None
    cert = Certificate.objects.select_related("project", "project__template", "participant").filter(pk=info.get("cid")).first()
    if cert is None or cert.project.public_slug != slug or cert.project.status != ProjectStatus.ACTIVE:
        return None, None
    return cert, cert.project


@never_cache
def receipt_result(request, slug):
    cert, project = _session_cert(request, slug)
    if cert is None:
        return redirect("certificates:receipt", slug=slug)
    return _noindex(render(request, "certificates/public/receipt_result.html", {
        "cert": cert, "project": project, "name": cert.participant.name, "date": services.jalali_str(project.issue_date),
        "seo": {"title": "گواهی شما", "robots": "noindex,nofollow"}}))


def _render_bytes(request, cert, project, fmt):
    job = services.Job(project)
    row = services.row_for_participant(cert.participant, cert)
    if fmt == "jpg":
        return services.jpeg_bytes(job, row, request, max_width=services.PREVIEW_WIDTH), "image/jpeg"
    if fmt == "png":
        return services.png_bytes(job, row, request), "image/png"
    return services.pdf_bytes(job, row, request), "application/pdf"


def _serve(request, slug, fmt):
    cert, project = _session_cert(request, slug)
    if cert is None or not cert.is_valid or project.template is None:
        raise Http404
    if not hit("certrender", client_ip(request), 40, 600):
        return HttpResponse("تعداد درخواست‌ها زیاد است؛ کمی صبر کنید.", status=429)
    try:
        data, ctype = _render_bytes(request, cert, project, fmt)
    except (services.TemplateFileError, OSError):
        _log(project, AccessKind.ERROR)
        return HttpResponse("ساخت گواهی با مشکل روبه‌رو شد؛ بعداً دوباره تلاش کنید.", status=500)
    return data, ctype, project, cert


@never_cache
def receipt_image(request, slug):
    out = _serve(request, slug, "jpg")
    if isinstance(out, HttpResponse):
        return out
    data, ctype, *_ = out
    return _noindex(HttpResponse(data, content_type=ctype))


@never_cache
def receipt_download(request, slug, fmt):
    if fmt not in ("png", "pdf"):
        raise Http404
    out = _serve(request, slug, fmt)
    if isinstance(out, HttpResponse):
        return out
    data, ctype, project, cert = out
    _log(project, AccessKind.DOWNLOAD_PNG if fmt == "png" else AccessKind.DOWNLOAD_PDF)
    resp = FileResponse(io.BytesIO(data), as_attachment=True, filename=f"certificate-{cert.serial}.{fmt}".replace("/", "-"),
                        content_type=ctype)
    return _noindex(resp)
