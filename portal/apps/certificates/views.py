"""
صفحه‌های عمومی (بدون ورود):

* /certificates/my/           «گواهی‌های من»: دکمهٔ صفحهٔ اصلی؛ فرد با کد ملی/شمارهٔ پرسنلی همهٔ گواهی‌های فعال خود را
                              (از همهٔ پروژه‌ها) می‌بیند، تک‌تک یا یکجا (ZIP) دانلود می‌کند
* /certificates/get/<slug>/   دریافت گواهی توسط خود فرد با کد ملی یا شمارهٔ پرسنلی (لینک اختصاصی یک پروژه)
* /certificates/verify/<id>/  استعلام اصالت با QR؛ وضعیت (معتبر/باطل) از دیتابیس خوانده می‌شود
  فقط اطلاعات محدود نمایش داده می‌شود؛ هرگز کد ملی، شمارهٔ پرسنلی یا موبایل.
"""
import io
import re
import time

from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.ratelimit import client_ip, hit

from . import captcha, excel, services
from .models import (AccessKind, AppreciationType, Certificate, CertAccessLog, CertKind, CertProject, CertStatus, Participant,
                     ProjectStatus)

VERIFY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,40}$")
FAIL_LIMIT, FAIL_WINDOW = 6, 15 * 60          # پس از ۶ جست‌وجوی ناموفق در ۱۵ دقیقه، قفل موقت
SESSION_TTL = 15 * 60                         # دسترسی به دانلود پس از یافتن گواهی: ۱۵ دقیقه


CAPTCHA_MSG = "کد داخل تصویر را وارد کنید."
CAPTCHA_WRONG = "کد تصویر درست نبود؛ کد جدید را وارد کنید."


def _captcha_gate(request, ctx, fails, posts_scope):
    """
    کپچای فقط‌وقتی‌لازم. ctx["captcha"] را برای نمایش/عدم نمایش تصویر در قالب می‌گذارد.
    خروجی: None = ادامه بده؛ "again" = فرم را دوباره نشان بده (تلاش ناموفق حساب نمی‌شود)؛
    "wrong" = کد غلط بود (به شمارندهٔ ناموفق‌ها اضافه می‌شود).
    """
    suspicious = request.method == "POST" and captcha.looks_automated(request)
    if suspicious:
        captcha.flag(request)
    need = captcha.required(request, fails, posts_scope)
    ctx["captcha"] = need
    if request.method != "POST" or not need:
        return None
    answer = request.POST.get("captcha", "")
    if not answer.strip():
        ctx["error"] = CAPTCHA_MSG
        captcha.check(request, "")              # کد قبلی بسوزد
        return "again"
    if not captcha.check(request, answer):
        ctx["error"] = CAPTCHA_WRONG
        return "wrong"
    return None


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
    fails = cache.get(_fail_key(slug, request), 0)
    if request.method == "POST":
        if not hit("certlookup", client_ip(request), 20, 600):
            return render(request, "429.html", status=429)
        if _locked(slug, request):
            ctx["error"] = "تعداد تلاش‌های ناموفق زیاد بوده است؛ ۱۵ دقیقه دیگر دوباره امتحان کنید."
            return _noindex(render(request, "certificates/public/receipt.html", ctx, status=429))
    blocked = _captcha_gate(request, ctx, fails, "certlookup")
    if blocked is not None:
        if blocked == "wrong":
            _count_fail(slug, request)
        return _noindex(render(request, "certificates/public/receipt.html", ctx))
    if request.method == "POST":
        cert = _find_certificate(project, request.POST.get("code", "")[:64])
        if cert is None:
            _count_fail(slug, request)
            _log(project, AccessKind.RECEIPT_FAIL)
            ctx["error"] = "گواهی‌ای با این مشخصات پیدا نشد. اطلاعات را بررسی کنید یا با برگزارکنندهٔ دوره تماس بگیرید."
            return _noindex(render(request, "certificates/public/receipt.html", ctx))
        request.session["cert_dl"] = {"slug": slug, "cid": cert.pk, "t": int(time.time())}
        _log(project, AccessKind.RECEIPT_OK)
        return redirect("certificates:receipt_result", slug=slug)
    captcha.mark_form_opened(request)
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
        "print_name": services.cert_file_base(cert),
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
    resp = FileResponse(io.BytesIO(data), as_attachment=True, filename=services.portal_filename(cert, fmt),
                        content_type=ctype)
    return _noindex(resp)


# ───────────────────────── «گواهی‌های من» (سراسری، همهٔ پروژه‌های فعال) ─────────────────────────
MY_KEY = "cert_my"
MY_TTL = 30 * 60                                   # دسترسی به نتیجه پس از جست‌وجو: ۳۰ دقیقه
MY_ZIP_FORMATS = ("pdf", "png")


def _my_fail_key(request):
    return f"certmyfail:{client_ip(request)}"


def _my_locked(request):
    return cache.get(_my_fail_key(request), 0) >= FAIL_LIMIT


def _my_count_fail(request):
    key = _my_fail_key(request)
    cache.add(key, 0, FAIL_WINDOW)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, FAIL_WINDOW)


def _my_certs(request) -> list:
    """گواهی‌های یافت‌شدهٔ همین مرورگر (فقط شناسه‌ها در نشست؛ کد ملی هرگز نگه‌داشته نمی‌شود)."""
    info = request.session.get(MY_KEY)
    if not info or time.time() - info.get("t", 0) > MY_TTL:
        return []
    ids = info.get("ids") or []
    if not ids:
        return []
    return list(Certificate.objects.filter(pk__in=ids, project__status=ProjectStatus.ACTIVE)
                .select_related("project", "project__template", "participant").order_by("-issued_at", "pk"))


def _my_find(request, vid):
    if not VERIFY_ID_RE.match(vid or ""):
        return None
    return next((c for c in _my_certs(request) if c.verify_id == vid), None)


def _my_item(cert):
    return {"cert": cert, "project": cert.project, "name": cert.participant.name,
            "date": services.jalali_str(cert.project.issue_date)}


# ───────────────────────── فهرست عمومی گواهی‌های صادرشده (زیر فرم «گواهی‌های من») ─────────────────────────
LIST_PAGE = 20
LIST_Q_MAX = 80


def _public_list_ctx(request):
    """
    فهرست دوره‌ها/پروژه‌های فعال با عنوان، آموزش‌دهنده/صادرکننده، زمان اجرا و صدور و تعداد گواهی.
    فقط اطلاعات خود دوره؛ نام یا کد ملی هیچ فردی هرگز در این فهرست نیست.
    جست‌وجو: ?q= (بدون نیاز به جاوااسکریپت)؛ صفحه‌بندی: ?page=
    """
    q = " ".join(request.GET.get("q", "").split())[:LIST_Q_MAX]
    qs = (CertProject.objects.filter(status=ProjectStatus.ACTIVE, is_listed=True)
          .exclude(template__kind=CertKind.APPRECIATION, appreciation_type=AppreciationType.PRIVATE)
          .select_related("template")
          .annotate(n_certs=Count("certificates", filter=Q(certificates__status=CertStatus.VALID)))
          .filter(n_certs__gt=0))
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(instructor_name__icontains=q) | Q(issuer_name__icontains=q))
    qs = qs.order_by("-issue_date", "-activated_at", "-pk")
    page = Paginator(qs, LIST_PAGE).get_page(request.GET.get("page"))
    items = [{
        "p": p, "kind": "تقدیرنامه" if p.is_appreciation else "گواهی",
        "requester": p.issuer_name,                       # صادرکننده / درخواست‌دهنده
        "instructor": p.instructor_name,                  # مجری / آموزش‌دهنده
        "exec": services.exec_range_str(p), "issued": services.jalali_str(p.issue_date), "n": p.n_certs,
        "level": p.get_edu_level_display() if p.edu_level else "",
        "scope": p.get_course_scope_display() if p.course_scope and not p.is_appreciation else "",
        "scope_key": p.course_scope if p.course_scope and not p.is_appreciation else "",
    } for p in page.object_list]
    return {"list_items": items, "list_page": page, "list_q": q}


@never_cache
@require_http_methods(["GET", "POST"])
def my(request):
    ctx = {"seo": {"title": "گواهی‌های من", "robots": "noindex,nofollow"},
           "allow_personnel": services.portal_allow_personnel()}
    ctx.update(_public_list_ctx(request))
    fails = cache.get(_my_fail_key(request), 0)
    if request.method == "POST":
        if not hit("certmy", client_ip(request), 20, 600):
            return render(request, "429.html", status=429)
        if _my_locked(request):
            ctx["error"] = "تعداد تلاش‌های ناموفق زیاد بوده است؛ ۱۵ دقیقه دیگر دوباره امتحان کنید."
            return _noindex(render(request, "certificates/public/my.html", ctx, status=429))
    blocked = _captcha_gate(request, ctx, fails, "certmy")
    if blocked is not None:
        if blocked == "wrong":
            _my_count_fail(request)
        return _noindex(render(request, "certificates/public/my.html", ctx))
    if request.method == "POST":
        certs = services.find_portal_certificates(request.POST.get("code", "")[:64])
        if not certs:
            _my_count_fail(request)
            ctx["error"] = "گواهی‌ای با این مشخصات پیدا نشد. اطلاعات را بررسی کنید یا با برگزارکنندهٔ دوره تماس بگیرید."
            return _noindex(render(request, "certificates/public/my.html", ctx))
        request.session[MY_KEY] = {"ids": [c.pk for c in certs], "t": int(time.time())}
        for project in {c.project_id: c.project for c in certs}.values():
            _log(project, AccessKind.RECEIPT_OK)
        return redirect("certificates:my_list")
    request.session.pop(MY_KEY, None)                  # ورود دوباره به فرم = پاک‌شدن نتیجهٔ قبلی (رایانهٔ مشترک)
    captcha.mark_form_opened(request)
    return _noindex(render(request, "certificates/public/my.html", ctx))


@never_cache
def my_list(request):
    certs = _my_certs(request)
    if not certs:
        return redirect("certificates:my")
    items = [_my_item(c) for c in certs]
    n_valid = sum(1 for i in items if i["cert"].is_valid and i["project"].template_id)
    return _noindex(render(request, "certificates/public/my_list.html", {
        "items": items, "n_valid": n_valid, "name": items[0]["name"],
        "seo": {"title": "گواهی‌های من", "robots": "noindex,nofollow"}}))


@never_cache
def my_detail(request, vid):
    cert = _my_find(request, vid)
    if cert is None:
        raise Http404
    item = _my_item(cert)
    return _noindex(render(request, "certificates/public/my_detail.html", {
        **item, "print_name": services.cert_file_base(cert), "seo": {"title": "گواهی من", "robots": "noindex,nofollow"}}))


def _my_cert_or_404(request, vid):
    cert = _my_find(request, vid)
    if cert is None or not cert.is_valid or cert.project.template is None:
        raise Http404
    return cert


@never_cache
def my_image(request, vid, size="full"):
    cert = _my_cert_or_404(request, vid)
    thumb = size == "thumb"
    ok = hit("certmythumb", client_ip(request), 200, 600) if thumb else hit("certmyrender", client_ip(request), 60, 600)
    if not ok:
        return HttpResponse("تعداد درخواست‌ها زیاد است؛ کمی صبر کنید.", status=429)
    try:
        data, ctype = services.portal_bytes(cert, "jpg", request, max_width=services.PORTAL_THUMB_WIDTH if thumb else None)
    except (services.TemplateFileError, OSError):
        _log(cert.project, AccessKind.ERROR)
        return HttpResponse("ساخت گواهی با مشکل روبه‌رو شد؛ بعداً دوباره تلاش کنید.", status=500)
    return _noindex(HttpResponse(data, content_type=ctype))


@never_cache
def my_download(request, vid, fmt):
    if fmt not in ("png", "pdf"):
        raise Http404
    cert = _my_cert_or_404(request, vid)
    if not hit("certmyrender", client_ip(request), 60, 600):
        return HttpResponse("تعداد درخواست‌ها زیاد است؛ کمی صبر کنید.", status=429)
    try:
        data, ctype = services.portal_bytes(cert, fmt, request)
    except (services.TemplateFileError, OSError):
        _log(cert.project, AccessKind.ERROR)
        return HttpResponse("ساخت گواهی با مشکل روبه‌رو شد؛ بعداً دوباره تلاش کنید.", status=500)
    _log(cert.project, AccessKind.DOWNLOAD_PNG if fmt == "png" else AccessKind.DOWNLOAD_PDF)
    return _noindex(FileResponse(io.BytesIO(data), as_attachment=True,
                                 filename=services.portal_filename(cert, fmt), content_type=ctype))


@never_cache
def my_zip(request, fmt="pdf"):
    if fmt not in MY_ZIP_FORMATS:
        raise Http404
    certs = [c for c in _my_certs(request) if c.is_valid and c.project.template_id]
    if not certs:
        raise Http404
    if not hit("certmyzip", client_ip(request), 6, 600):
        return HttpResponse("تعداد درخواست‌ها زیاد است؛ کمی صبر کنید.", status=429)
    try:
        fh = services.build_portal_zip(certs, fmt, request)
    except (services.TemplateFileError, OSError):
        for project in {c.project_id: c.project for c in certs}.values():
            _log(project, AccessKind.ERROR)
        return HttpResponse("ساخت فایل ZIP با مشکل روبه‌رو شد؛ بعداً دوباره تلاش کنید.", status=500)
    kind = AccessKind.DOWNLOAD_PNG if fmt == "png" else AccessKind.DOWNLOAD_PDF
    for c in certs:
        _log(c.project, kind)
    return _noindex(FileResponse(fh, as_attachment=True, filename="گواهی‌های من.zip", content_type="application/zip"))
