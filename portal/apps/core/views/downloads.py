import mimetypes
from urllib.parse import quote

from django.conf import settings
from django.db.models import F
from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header

from apps.core.models import Attachment


def _parent_visible(att, user):
    """پیوست فقط وقتی قابل دریافت است که «والدش» برای همین کاربر قابل‌دیدن باشد (ضد IDOR روی فایل‌ها)."""
    parent = att.content_object
    if parent is None:
        return False
    if hasattr(parent, "festival_id"):  # نتیجهٔ جشنواره: منتشرشده + جشنوارهٔ والد قابل‌دیدن
        return parent.is_published and type(parent.festival)._default_manager.visible_to(user).filter(pk=parent.festival_id).exists()
    manager = type(parent)._default_manager
    return hasattr(manager, "visible_to") and manager.visible_to(user).filter(pk=parent.pk).exists()


def _safe_storage_name(name):
    """نام ذخیره‌شدهٔ فایل باید نسبی و بدون «..» باشد (دفاع در عمق؛ نام‌ها از upload_to_uuid می‌آیند)."""
    parts = (name or "").replace("\\", "/").split("/")
    return bool(name) and not name.startswith("/") and ".." not in parts


def _x_accel_response(att):
    """
    Django فقط اجازه را بررسی کرده؛ خود فایل را nginx می‌فرستد (بدون درگیر کردن worker پایتون؛ Range/ادامهٔ دانلود هم پشتیبانی می‌شود).
    نیازمند location داخلی PROTECTED_MEDIA_URL در nginx.
    """
    response = HttpResponse()
    response["X-Accel-Redirect"] = settings.PROTECTED_MEDIA_URL.rstrip("/") + "/" + quote(att.file.name)
    name = att.original_name or att.file.name.rsplit("/", 1)[-1]
    response["Content-Type"] = mimetypes.guess_type(name)[0] or "application/octet-stream"
    response["Content-Disposition"] = content_disposition_header(True, name)
    response["X-Content-Type-Options"] = "nosniff"
    return response


def attachment_download(request, pk):
    att = get_object_or_404(Attachment.objects.prefetch_related("content_object"), pk=pk, is_public=True)
    if not _parent_visible(att, request.user):
        raise Http404
    if att.external_url:
        Attachment.objects.filter(pk=att.pk).update(download_count=F("download_count") + 1)
        return HttpResponseRedirect(att.external_url)  # فقط http(s) و میزبان‌های مجاز (در clean مدل اعتبارسنجی شده)
    if not att.file or not _safe_storage_name(att.file.name):
        raise Http404
    if getattr(settings, "USE_X_ACCEL_REDIRECT", False):
        if not att.file.storage.exists(att.file.name):
            raise Http404
        Attachment.objects.filter(pk=att.pk).update(download_count=F("download_count") + 1)
        return _x_accel_response(att)
    try:
        handle = att.file.open("rb")
    except FileNotFoundError:
        raise Http404
    Attachment.objects.filter(pk=att.pk).update(download_count=F("download_count") + 1)
    response = FileResponse(handle, as_attachment=True, filename=att.original_name or None)
    response["X-Content-Type-Options"] = "nosniff"
    return response
