from django.db.models import F
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404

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


def attachment_download(request, pk):
    att = get_object_or_404(Attachment.objects.prefetch_related("content_object"), pk=pk, is_public=True)
    if not _parent_visible(att, request.user):
        raise Http404
    Attachment.objects.filter(pk=att.pk).update(download_count=F("download_count") + 1)
    if att.external_url:
        return HttpResponseRedirect(att.external_url)  # فقط http(s) و میزبان‌های مجاز (در clean مدل اعتبارسنجی شده)
    if not att.file:
        raise Http404
    try:
        handle = att.file.open("rb")
    except FileNotFoundError:
        raise Http404
    response = FileResponse(handle, as_attachment=True, filename=att.original_name or None)
    response["X-Content-Type-Options"] = "nosniff"
    return response
