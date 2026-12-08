"""
«تنظیمات سایت» در داشبورد (فقط مدیر): بنرهای صفحهٔ اصلی، افراد (مدرس/نویسنده)، دسته‌بندی‌ها، برچسب‌ها،
سال‌های تحصیلی، سامانه‌های مرتبط و منوها. پیش‌تر این‌ها فقط از Django Admin در دسترس بودند.

الگوی کار مثل «ساختار آموزشی» است: یک مجموعه view عمومی که با کلید `entity` برای هر مدل کار می‌کند.
حذف قطعی است و فایل‌های مدل (تصویر بنر، عکس فرد، لوگو) همراهش پاک می‌شوند؛ اثر حذف قبل از تأیید نشان داده می‌شود.
"""
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, ProtectedError, Q, RestrictedError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.core.models import AcademicYear, Banner, Menu, MenuItem, RelatedSystem, Tag
from apps.curriculum.models import Stage
from apps.core.widgets import JalaliDateTimeInput
from apps.curriculum.dashboard_views import deletion_impact
from apps.news.models import NewsCategory
from apps.people.models import Person
from apps.reports.models import ReportCategory
from apps.teacher_resources.models import ResourceCategory

import logging

from . import activity
from .views import AdminOnlyMixin

logger = logging.getLogger(__name__)

TITLE = "تنظیمات سایت"


# ───────────────────────── فرم‌ها ─────────────────────────
class _SlugLockedOnEdit(forms.ModelForm):
    """اسلاگ فقط هنگام ایجاد قابل‌تعیین است (آدرس‌ها پایدار بمانند)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        if "slug" in self.fields and self.instance.pk:
            self.fields["slug"].disabled = True


class _DateTimeForm(forms.ModelForm):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for f in self.fields.values():
            if isinstance(f, forms.DateTimeField):
                f.widget = JalaliDateTimeInput()
                f.input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]


class BannerForm(_DateTimeForm):
    class Meta:
        model = Banner
        fields = ("placement", "title", "subtitle", "image", "mobile_image", "alt_text", "link_url", "button_text",
                  "order", "is_active", "starts_at", "ends_at")


class PersonForm(forms.ModelForm):
    class Meta:
        model = Person
        fields = ("first_name", "last_name", "title", "workplace", "photo", "bio", "email", "phone",
                  "show_contact_publicly", "is_active")


class NewsCategoryForm(_SlugLockedOnEdit):
    class Meta:
        model = NewsCategory
        fields = ("name", "slug", "order", "is_active")


class ResourceCategoryForm(_SlugLockedOnEdit):
    class Meta:
        model = ResourceCategory
        fields = ("name", "slug", "parent", "description", "order", "is_active")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        qs = ResourceCategory.objects.all()
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        self.fields["parent"].queryset = qs


class ReportCategoryForm(_SlugLockedOnEdit):
    class Meta:
        model = ReportCategory
        fields = ("name", "slug", "parent", "order", "is_active")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        qs = ReportCategory.objects.all()
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        self.fields["parent"].queryset = qs


class TagForm(_SlugLockedOnEdit):
    class Meta:
        model = Tag
        fields = ("name", "slug")


class AcademicYearForm(forms.ModelForm):
    class Meta:
        model = AcademicYear
        fields = ("start_year", "is_current")

    def _get_validation_exclusions(self):
        # محدودیت «فقط یک سال جاری» را خودِ save() با برداشتن علامت سال قبلی رعایت می‌کند، نه خطای اعتبارسنجی
        return super()._get_validation_exclusions() | {"is_current"}

    def save(self, commit=True):
        obj = super().save(commit=False)
        if commit:
            with transaction.atomic():
                if obj.is_current:  # فقط یک سال جاری می‌تواند باشد
                    AcademicYear.objects.exclude(pk=obj.pk).update(is_current=False)
                obj.save()
        return obj


class RelatedSystemForm(forms.ModelForm):
    class Meta:
        model = RelatedSystem
        fields = ("title", "description", "url", "logo", "is_external", "open_in_new_tab", "visibility", "order", "is_active")


class MenuForm(forms.ModelForm):
    class Meta:
        model = Menu
        fields = ("key", "name")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        if self.instance.pk:  # قالب‌ها منو را با همین کلید می‌خوانند
            self.fields["key"].disabled = True


class BaseMenuItemFormSet(forms.BaseInlineFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        qs = MenuItem.objects.filter(parent__isnull=True)
        qs = qs.filter(menu_id=self.instance.pk) if self.instance.pk else qs.none()
        if form.instance.pk:
            qs = qs.exclude(pk=form.instance.pk)
        form.fields["parent"].queryset = qs
        form.fields["parent"].required = False
        form.fields["parent"].label = "زیرمنوی (والد)"


MenuItemFormSet = forms.inlineformset_factory(
    Menu, MenuItem, formset=BaseMenuItemFormSet, extra=2, can_delete=True,
    fields=("title", "url", "parent", "order", "visibility", "open_in_new_tab", "is_active"),
)


# ───────────────────────── تعریف موجودیت‌ها ─────────────────────────
@dataclass
class Entity:
    key: str
    model: type
    title: str            # جمع
    singular: str
    form: type
    columns: list         # [(سرستون، fn(obj) → متن)]
    help: str = ""
    search: tuple = ()
    select_related: tuple = ()
    annotate: dict = field(default_factory=dict)
    order_by: tuple = ()
    thumb: Callable = None          # fn(obj) → URL تصویر کوچک
    formset: type = None            # فرم‌ست درون‌خطی (آیتم‌های منو)
    icon: str = "grid"


def _yn(v):
    return "بله" if v else "خیر"


def _banner_state(b):
    now = timezone.now()
    if not b.is_active:
        return "غیرفعال"
    if b.starts_at and b.starts_at > now:
        return "در انتظار شروع"
    if b.ends_at and b.ends_at < now:
        return "منقضی"
    return "در حال نمایش"


ENTITIES = {e.key: e for e in [
    Entity("banners", Banner, "بنرها و اسلایدر صفحهٔ اول", "بنر", BannerForm,
           [("عنوان", lambda o: o.title), ("محل نمایش", lambda o: o.get_placement_display()),
            ("وضعیت", _banner_state), ("ترتیب", lambda o: o.order)],
           help="اسلایدر و بنرهای صفحهٔ اصلی. تاریخ شروع/پایان نمایش اختیاری است.",
           search=("title", "subtitle"), thumb=lambda o: o.image.url if o.image else "", icon="star"),
    Entity("people", Person, "افراد (مدرس / نویسنده)", "شخص", PersonForm,
           [("نام", lambda o: o.full_name), ("سمت", lambda o: o.title or "—"), ("محل خدمت", lambda o: o.workplace or "—"),
            ("فعال", lambda o: _yn(o.is_active))],
           help="از اینجا مدرس وبینار و نویسندهٔ محتوا را تعریف می‌کنید.",
           search=("first_name", "last_name", "title", "workplace"), thumb=lambda o: o.photo.url if o.photo else "", icon="users"),
    Entity("news-categories", NewsCategory, "دسته‌های خبر", "دستهٔ خبر", NewsCategoryForm,
           [("نام", lambda o: o.name), ("ترتیب", lambda o: o.order), ("فعال", lambda o: _yn(o.is_active)),
            ("تعداد خبر", lambda o: o.items_n)],
           search=("name",), annotate={"items_n": Count("news", distinct=True)}, icon="news"),
    Entity("resource-categories", ResourceCategory, "دسته‌های آموزش معلمان", "دسته", ResourceCategoryForm,
           [("نام", lambda o: o.name), ("والد", lambda o: o.parent.name if o.parent_id else "—"), ("ترتیب", lambda o: o.order),
            ("فعال", lambda o: _yn(o.is_active))],
           search=("name",), select_related=("parent",), icon="book"),
    Entity("report-categories", ReportCategory, "دسته‌های گزارش", "دسته", ReportCategoryForm,
           [("نام", lambda o: o.name), ("والد", lambda o: o.parent.name if o.parent_id else "—"), ("ترتیب", lambda o: o.order),
            ("فعال", lambda o: _yn(o.is_active))],
           search=("name",), select_related=("parent",), icon="file"),
    Entity("tags", Tag, "برچسب‌ها", "برچسب", TagForm,
           [("نام", lambda o: o.name), ("نشانی", lambda o: o.slug)], search=("name", "slug"), icon="file"),
    Entity("academic-years", AcademicYear, "سال‌های تحصیلی", "سال تحصیلی", AcademicYearForm,
           [("سال", lambda o: str(o)), ("جاری", lambda o: _yn(o.is_current))], icon="clock"),
    Entity("related-systems", RelatedSystem, "سامانه‌های مرتبط", "سامانه", RelatedSystemForm,
           [("عنوان", lambda o: o.title), ("نشانی", lambda o: o.url), ("بیرونی", lambda o: _yn(o.is_external)),
            ("فعال", lambda o: _yn(o.is_active)), ("ترتیب", lambda o: o.order)],
           search=("title", "url"), thumb=lambda o: o.logo.url if o.logo else "", icon="globe"),
    Entity("menus", Menu, "منوها (سربرگ / پابرگ)", "منو", MenuForm,
           [("نام", lambda o: o.name), ("کلید", lambda o: o.key), ("تعداد آیتم", lambda o: o.items_n)],
           help="کلید منو را قالب‌های سایت می‌خوانند و بعد از ساخت قابل تغییر نیست.",
           search=("name", "key"), annotate={"items_n": Count("items", distinct=True)}, formset=MenuItemFormSet, icon="menu"),
]}


def _get(key):
    try:
        return ENTITIES[key]
    except KeyError:
        raise Http404 from None


def _list_url(e, q=""):
    url = reverse("dashboard:data_list", args=[e.key])
    return url + ("?" + urlencode({"q": q}) if q else "")


# ───────────────────────── صفحهٔ اصلی ─────────────────────────
class BaseDataHomeView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/basedata_home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["entities"] = [{"e": e, "count": e.model.objects.count()} for e in ENTITIES.values()]
        return ctx


# ───────────────────────── فهرست ─────────────────────────
class BaseDataListView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/basedata_list.html"
    per_page = 40

    def get_context_data(self, entity, **kwargs):
        from django.core.paginator import Paginator

        ctx = super().get_context_data(**kwargs)
        e = _get(entity)
        qs = e.model.objects.all()
        if e.select_related:
            qs = qs.select_related(*e.select_related)
        if e.annotate:
            qs = qs.annotate(**e.annotate)
        q = self.request.GET.get("q", "").strip()[:100]
        if q and e.search:
            cond = Q()
            for f in e.search:
                cond |= Q(**{f"{f}__icontains": q})
            qs = qs.filter(cond)
        if not qs.ordered:
            qs = qs.order_by("-id")
        page = Paginator(qs, self.per_page).get_page(self.request.GET.get("page"))
        rows = [{"obj": o, "cells": [fn(o) for _, fn in e.columns], "thumb": e.thumb(o) if e.thumb else ""} for o in page.object_list]
        ctx.update(entity=e, rows=rows, page_obj=page, headers=[h for h, _ in e.columns], q=q,
                   entities=list(ENTITIES.values()), has_thumb=bool(e.thumb))
        return ctx


# ───────────────────────── ایجاد / ویرایش ─────────────────────────
class BaseDataFormView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/basedata_form.html"
    obj = None

    def dispatch(self, request, *args, **kwargs):
        self.entity = _get(kwargs["entity"])
        return super().dispatch(request, *args, **kwargs)

    def get_object(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(self.entity.model, pk=pk) if pk else None

    def build(self, data=None, files=None):
        form = self.entity.form(data, files, instance=self.obj)
        fs = self.entity.formset(data, files, instance=self.obj or self.entity.model()) if self.entity.formset else None
        return form, fs

    def get(self, request, *args, **kwargs):
        self.obj = self.get_object()
        return self.render(*self.build())

    def post(self, request, *args, **kwargs):
        self.obj = self.get_object()
        is_new = self.obj is None
        form, fs = self.build(request.POST, request.FILES)
        valid = form.is_valid()
        if fs is not None:
            valid = fs.is_valid() and valid
        if valid:
            summary = "" if is_new else activity.changes(form, [fs] if fs is not None else [])
            try:
                with transaction.atomic():
                    obj = form.save()
                    if fs is not None:
                        fs.instance = obj
                        fs.save()
            except Exception:  # noqa: BLE001
                logger.exception("basedata save failed: %s", self.entity.key)
                activity.log(request.user, activity.A.ERROR, label=str(self.obj or ""), module=self.entity.singular,
                             detail="ذخیره ناموفق بود")
                form.add_error(None, "ذخیره‌سازی ناموفق بود و چیزی تغییر نکرد. دوباره تلاش کنید.")
                return self.render(form, fs, status=400)
            activity.log(request.user, activity.A.CREATE if is_new else activity.A.UPDATE, obj, module=self.entity.singular,
                         detail=summary)
            messages.success(request, f"{self.entity.singular} «{obj}» {'ایجاد و ذخیره' if is_new else 'ذخیره'} شد.")
            target = (reverse("dashboard:data_edit", args=[self.entity.key, obj.pk]) if "_continue" in request.POST
                      else _list_url(self.entity))
            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse({"ok": True, "redirect": target})
            return redirect(target)
        return self.render(form, fs, status=400)

    def render(self, form, fs, status=200):
        media = form.media + fs.media if fs is not None else form.media
        extra = {}
        if self.entity.key == "menus" and self.obj is not None:
            extra["top_items"] = self.obj.items.filter(parent__isnull=True).order_by("order", "id")
        ctx = self.get_context_data(form=form, fs=fs, entity=self.entity, obj=self.obj, is_new=self.obj is None,
                                    media=media, back_url=_list_url(self.entity), **extra)
        return render(self.request, self.template_name, ctx, status=status)


# ───────────────────────── ساخت خودکار زیرمنوی مقاطع ─────────────────────────
class MenuStageSubmenuView(AdminOnlyMixin, View):
    """
    زیر یکی از آیتم‌های منو (مثلاً «آموزش معلمان») برای هر مقطع فعال یک زیرمنو می‌سازد
    (ابتدایی، متوسطه اول، متوسطه دوم، ...) با نشانی «<نشانی آیتم>?stage=<اسلاگ مقطع>».
    مقطعی که قبلاً زیرمنو دارد دوباره ساخته نمی‌شود؛ پس هر وقت مقطع تازه‌ای اضافه کردید دوباره بزنید.
    """

    http_method_names = ["post"]

    def post(self, request, pk):
        menu = get_object_or_404(Menu, pk=pk)
        back = reverse("dashboard:data_edit", args=["menus", menu.pk])
        parent = MenuItem.objects.filter(menu=menu, parent__isnull=True, pk=request.POST.get("parent") or 0).first()
        if parent is None:
            messages.error(request, "آیتم والد را انتخاب کنید.")
            return redirect(back)
        base = parent.url.split("?", 1)[0]
        start = parent.children.count()
        created = 0
        for stage in Stage.objects.filter(is_active=True).order_by("order", "name"):
            _, made = MenuItem.objects.get_or_create(
                menu=menu, parent=parent, title=stage.name,
                defaults={"url": f"{base}?stage={stage.slug}", "order": start + created})
            created += made
        if created:
            activity.log(request.user, activity.A.UPDATE, menu, module="منو", detail=f"{created} زیرمنوی مقطع برای «{parent.title}»")
            messages.success(request, f"{created} زیرمنو زیر «{parent.title}» ساخته شد.")
        else:
            messages.info(request, "همهٔ مقاطع فعال از قبل زیرمنو دارند.")
        return redirect(back)


# ───────────────────────── حذف ─────────────────────────
class BaseDataDeleteView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/basedata_delete.html"

    def dispatch(self, request, *args, **kwargs):
        self.entity = _get(kwargs["entity"])
        return super().dispatch(request, *args, **kwargs)

    def get_obj(self):
        return get_object_or_404(self.entity.model, pk=self.kwargs["pk"])

    def get(self, request, *args, **kwargs):
        obj = self.get_obj()
        return render(request, self.template_name, self.get_context_data(
            obj=obj, entity=self.entity, impact=deletion_impact(obj), back_url=_list_url(self.entity)))

    def post(self, request, *args, **kwargs):
        obj = self.get_obj()
        label = str(obj)
        try:
            with transaction.atomic():
                obj.delete()
        except (ProtectedError, RestrictedError):
            messages.error(request, f"«{label}» حذف نشد: مورد دیگری به آن وابسته است. به‌جای حذف می‌توانید آن را غیرفعال کنید.")
            return redirect(reverse("dashboard:data_delete", args=[self.entity.key, self.kwargs["pk"]]))
        activity.log(request.user, activity.A.PURGE, label=label, module=self.entity.singular, object_id=self.kwargs["pk"])
        messages.success(request, f"{self.entity.singular} «{label}» حذف شد.")
        return redirect(_list_url(self.entity))
