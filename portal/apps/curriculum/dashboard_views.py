"""
مدیریت ساختار آموزشی از داشبورد (فقط مدیر): مقطع ← پایه / رشته ← درس ← فصل ← مبحث.

یک مجموعه view عمومی است که با پارامتر `entity` (آدرس) برای هر شش مدل کار می‌کند؛ هر مدل فقط با یک
تعریف `Entity` (فرم، ستون‌ها، فیلترها) معرفی می‌شود. حذف سخت است (این مدل‌ها حذف نرم ندارند)، پس:
  * اگر رکوردی با PROTECT به آن وصل باشد (مثلاً محتوایی در یک درس)، حذف مسدود و دلیلش نمایش داده می‌شود؛
  * اثر حذف (آنچه خالی‌پایه/فصل می‌شود یا همراهش پاک می‌شود) پیش از تأیید نشان داده می‌شود؛
  * برای کنار گذاشتن بدون حذف، گزینهٔ «فعال» در فرم ویرایش هست.
"""
from dataclasses import dataclass, field
from typing import Callable

from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q, deletion
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.generic import TemplateView

import logging

from apps.dashboard import activity
from apps.dashboard.views import AdminOnlyMixin

logger = logging.getLogger(__name__)

from .models import Chapter, Course, Grade, Stage, StudyField, Topic


# ───────────────────────── فرم‌ها (فیلدهای صریح) ─────────────────────────
class _SlugOnCreateMixin:
    """اسلاگ فقط هنگام ایجاد قابل‌تعیین است؛ بعد از آن قفل می‌شود (آدرس‌ها پایدار بمانند)."""

    def _lock_slug(self):
        if "slug" in self.fields and self.instance.pk:
            self.fields["slug"].disabled = True


class StageForm(_SlugOnCreateMixin, forms.ModelForm):
    class Meta:
        model = Stage
        fields = ("name", "slug", "order", "is_active")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._lock_slug()


class StudyFieldForm(_SlugOnCreateMixin, forms.ModelForm):
    class Meta:
        model = StudyField
        fields = ("name", "slug", "stages", "order", "is_active")
        widgets = {"stages": forms.CheckboxSelectMultiple}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._lock_slug()


class GradeForm(forms.ModelForm):
    class Meta:
        model = Grade
        fields = ("stage", "name", "order")


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ("stage", "name", "order", "is_active")


class ChapterForm(forms.ModelForm):
    class Meta:
        model = Chapter
        fields = ("course", "grade", "title", "order")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["course"].queryset = Course.objects.select_related("stage")
        self.fields["grade"].queryset = Grade.objects.select_related("stage")
        self.fields["grade"].help_text = "اختیاری؛ باید از همان مقطعِ درس باشد."


class TopicForm(forms.ModelForm):
    class Meta:
        model = Topic
        fields = ("chapter", "title", "order")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["chapter"].queryset = Chapter.objects.select_related("course__stage")
        self.fields["chapter"].label_from_instance = lambda c: f"{c.title} — {c.course.name} ({c.course.stage.name})"


# ───────────────────────── تعریف هر موجودیت ─────────────────────────
@dataclass
class Entity:
    key: str
    model: type
    title: str            # جمع: «پایه‌ها»
    singular: str         # «پایه»
    form: type
    columns: list         # [(سرستون، fn(obj) → متن)]
    search: tuple = ()
    select_related: tuple = ()
    annotate: dict = field(default_factory=dict)
    filters: tuple = ()   # نام‌های GET مجاز: stage | course | chapter
    list_params: Callable = lambda obj: {}   # فیلتری که پس از ذخیره/حذف در فهرست حفظ می‌شود


def _stages(o):
    return "، ".join(s.name for s in o.stages.all()) or "—"


ENTITIES = {e.key: e for e in [
    Entity("stages", Stage, "مقاطع", "مقطع", StageForm,
           [("نام", lambda o: o.name), ("ترتیب", lambda o: o.order), ("فعال", lambda o: "بله" if o.is_active else "خیر"),
            ("پایه‌ها", lambda o: o.grades_n), ("درس‌ها", lambda o: o.courses_n)],
           search=("name",), annotate={"grades_n": Count("grades", distinct=True), "courses_n": Count("courses", distinct=True)}),
    Entity("grades", Grade, "پایه‌ها", "پایه", GradeForm,
           [("نام", lambda o: o.name), ("مقطع", lambda o: o.stage.name), ("ترتیب", lambda o: o.order)],
           search=("name",), select_related=("stage",), filters=("stage",),
           list_params=lambda o: {"stage": o.stage_id}),
    Entity("study-fields", StudyField, "رشته‌ها", "رشته", StudyFieldForm,
           [("نام", lambda o: o.name), ("مقاطع", _stages), ("ترتیب", lambda o: o.order),
            ("فعال", lambda o: "بله" if o.is_active else "خیر")],
           search=("name",)),
    Entity("courses", Course, "درس‌ها", "درس", CourseForm,
           [("نام", lambda o: o.name), ("مقطع", lambda o: o.stage.name), ("ترتیب", lambda o: o.order),
            ("فعال", lambda o: "بله" if o.is_active else "خیر"), ("فصل‌ها", lambda o: o.chapters_n)],
           search=("name",), select_related=("stage",), annotate={"chapters_n": Count("chapters", distinct=True)},
           filters=("stage",), list_params=lambda o: {"stage": o.stage_id}),
    Entity("chapters", Chapter, "فصل‌ها", "فصل", ChapterForm,
           [("عنوان", lambda o: o.title), ("درس", lambda o: f"{o.course.name} ({o.course.stage.name})"),
            ("پایه", lambda o: o.grade.name if o.grade_id else "—"), ("ترتیب", lambda o: o.order),
            ("مباحث", lambda o: o.topics_n)],
           search=("title",), select_related=("course__stage", "grade"), annotate={"topics_n": Count("topics", distinct=True)},
           filters=("stage", "course"), list_params=lambda o: {"course": o.course_id}),
    Entity("topics", Topic, "مباحث", "مبحث", TopicForm,
           [("عنوان", lambda o: o.title), ("فصل", lambda o: o.chapter.title),
            ("درس", lambda o: f"{o.chapter.course.name} ({o.chapter.course.stage.name})"), ("ترتیب", lambda o: o.order)],
           search=("title",), select_related=("chapter__course__stage",), filters=("course", "chapter"),
           list_params=lambda o: {"course": o.chapter.course_id, "chapter": o.chapter_id}),
]}

# فیلدهای FK که با ?stage=… / ?course=… از لینک «افزودن» پیش‌پر می‌شوند
PREFILL = ("stage", "course", "chapter", "grade")


def _get_entity(key):
    try:
        return ENTITIES[key]
    except KeyError:
        raise Http404 from None


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _list_url(entity, params=None):
    url = reverse("dashboard:curriculum_list", args=[entity.key])
    params = {k: v for k, v in (params or {}).items() if v}
    if params:
        from urllib.parse import urlencode

        url += "?" + urlencode(params)
    return url


# ───────────────────────── صفحهٔ اصلی ─────────────────────────
class CurriculumHomeView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/curriculum_home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        stages = list(
            Stage.objects.prefetch_related("grades", "courses", "study_fields").order_by("order", "name")
        )
        chapter_counts = dict(
            Course.objects.annotate(n=Count("chapters")).values_list("pk", "n")
        )
        for s in stages:
            s.course_rows = [(c, chapter_counts.get(c.pk, 0)) for c in s.courses.all()]
        ctx.update(
            stages=stages,
            entities=[{"e": e, "count": e.model.objects.count()} for e in ENTITIES.values()],
        )
        return ctx


# ───────────────────────── فهرست ─────────────────────────
class CurriculumListView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/curriculum_list.html"
    per_page = 40

    def get_context_data(self, entity, **kwargs):
        ctx = super().get_context_data(**kwargs)
        e = _get_entity(entity)
        req = self.request
        qs = e.model.objects.all()
        if e.select_related:
            qs = qs.select_related(*e.select_related)
        if e.annotate:
            qs = qs.annotate(**e.annotate)
        if e.key == "study-fields":
            qs = qs.prefetch_related("stages")

        stage_id, course_id, chapter_id = (_int(req.GET.get(k)) for k in ("stage", "course", "chapter"))
        if "stage" in e.filters and stage_id:
            qs = qs.filter(stage_id=stage_id) if e.key in ("grades", "courses") else qs.filter(course__stage_id=stage_id)
        if "course" in e.filters and course_id:
            qs = qs.filter(course_id=course_id) if e.key == "chapters" else qs.filter(chapter__course_id=course_id)
        if "chapter" in e.filters and chapter_id:
            qs = qs.filter(chapter_id=chapter_id)
        q = req.GET.get("q", "").strip()[:100]
        if q and e.search:
            cond = Q()
            for f in e.search:
                cond |= Q(**{f"{f}__icontains": q})
            qs = qs.filter(cond)

        from django.core.paginator import Paginator

        page = Paginator(qs, self.per_page).get_page(req.GET.get("page"))
        rows = [{"obj": o, "cells": [fn(o) for _, fn in e.columns]} for o in page.object_list]

        filters = []
        if "stage" in e.filters:
            filters.append({"name": "stage", "label": "همهٔ مقاطع", "current": stage_id,
                            "choices": [(s.pk, s.name) for s in Stage.objects.order_by("order", "name")]})
        if "course" in e.filters:
            courses = Course.objects.select_related("stage")
            if stage_id:
                courses = courses.filter(stage_id=stage_id)
            filters.append({"name": "course", "label": "همهٔ درس‌ها", "current": course_id,
                            "choices": [(c.pk, f"{c.name} ({c.stage.name})") for c in courses]})
        if "chapter" in e.filters and course_id:
            filters.append({"name": "chapter", "label": "همهٔ فصل‌ها", "current": chapter_id,
                            "choices": [(c.pk, c.title) for c in Chapter.objects.filter(course_id=course_id)]})

        prefill = {k: v for k, v in (("stage", stage_id), ("course", course_id), ("chapter", chapter_id)) if v}
        create_url = reverse("dashboard:curriculum_create", args=[e.key])
        if prefill:
            from urllib.parse import urlencode

            create_url += "?" + urlencode(prefill)
        ctx.update(entity=e, rows=rows, page_obj=page, headers=[h for h, _ in e.columns], filters=filters,
                   q=q, create_url=create_url, entities=list(ENTITIES.values()))
        return ctx


# ───────────────────────── ایجاد / ویرایش ─────────────────────────
class CurriculumFormView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/curriculum_form.html"
    obj = None

    def dispatch(self, request, *args, **kwargs):
        self.entity = _get_entity(kwargs["entity"])
        return super().dispatch(request, *args, **kwargs)

    def get_object(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(self.entity.model, pk=pk) if pk else None

    def initial(self):
        out = {}
        if self.obj is None:
            for name in PREFILL:
                val = _int(self.request.GET.get(name))
                if val and name in self.entity.form.base_fields:
                    out[name] = val
        return out

    def get(self, request, *args, **kwargs):
        self.obj = self.get_object()
        form = self.entity.form(instance=self.obj, initial=self.initial())
        return self.render(form)

    def post(self, request, *args, **kwargs):
        self.obj = self.get_object()
        form = self.entity.form(request.POST, instance=self.obj)
        if form.is_valid():
            is_new = self.obj is None
            summary = "" if is_new else activity.changes(form)
            try:
                obj = form.save()
            except Exception:  # noqa: BLE001
                logger.exception("curriculum save failed: %s", self.entity.key)
                activity.log(request.user, activity.A.ERROR, label=str(self.obj or ""), module=self.entity.singular,
                             detail="ذخیره ناموفق بود")
                form.add_error(None, "ذخیره‌سازی ناموفق بود و چیزی تغییر نکرد. دوباره تلاش کنید.")
                return self.render(form, status=400)
            activity.log(request.user, activity.A.CREATE if is_new else activity.A.UPDATE, obj, module=self.entity.singular,
                         detail=summary)
            messages.success(request, f"{self.entity.singular} «{obj}» {'ایجاد و ذخیره' if is_new else 'ذخیره'} شد.")
            return redirect(_list_url(self.entity, self.entity.list_params(obj)))
        return self.render(form, status=400)

    def render(self, form, status=200):
        ctx = self.get_context_data(form=form, entity=self.entity, obj=self.obj, is_new=self.obj is None,
                                    media=form.media, back_url=_list_url(self.entity))
        return render(self.request, self.template_name, ctx, status=status)


# ───────────────────────── حذف ─────────────────────────
def deletion_impact(obj):
    """آنچه با حذف این رکورد اتفاق می‌افتد، بدون هیچ تغییری در دیتابیس."""
    blocked, cascaded, detached = [], [], []
    for rel in obj._meta.related_objects:
        model = rel.related_model
        name = model._meta.verbose_name_plural
        if rel.many_to_many:
            n = getattr(obj, rel.get_accessor_name()).count()
            if n:
                detached.append((name, n))
            continue
        n = model._base_manager.filter(**{rel.field.name: obj}).count()
        if not n:
            continue
        if rel.on_delete is deletion.PROTECT or rel.on_delete is deletion.RESTRICT:
            blocked.append((name, n))
        elif rel.on_delete is deletion.CASCADE:
            cascaded.append((name, n))
        else:  # SET_NULL / SET_DEFAULT
            detached.append((name, n))
    return {"blocked": blocked, "cascaded": cascaded, "detached": detached}


class CurriculumDeleteView(AdminOnlyMixin, TemplateView):
    template_name = "dashboard/curriculum_delete.html"

    def dispatch(self, request, *args, **kwargs):
        self.entity = _get_entity(kwargs["entity"])
        return super().dispatch(request, *args, **kwargs)

    def get_obj(self):
        return get_object_or_404(self.entity.model, pk=self.kwargs["pk"])

    def get(self, request, *args, **kwargs):
        obj = self.get_obj()
        ctx = self.get_context_data(obj=obj, entity=self.entity, impact=deletion_impact(obj),
                                    back_url=_list_url(self.entity, self.entity.list_params(obj)))
        return render(request, self.template_name, ctx)

    def post(self, request, *args, **kwargs):
        obj = self.get_obj()
        params = self.entity.list_params(obj)
        label = str(obj)
        try:
            with transaction.atomic():
                obj.delete()
        except (deletion.ProtectedError, deletion.RestrictedError):
            messages.error(request, f"«{label}» حذف نشد: مورد دیگری به آن وابسته است. "
                                    "به‌جای حذف می‌توانید آن را غیرفعال کنید.")
            return redirect(reverse("dashboard:curriculum_delete", args=[self.entity.key, obj.pk]))
        activity.log(request.user, activity.A.PURGE, label=label, module=self.entity.singular, object_id=self.kwargs["pk"])
        messages.success(request, f"{self.entity.singular} «{label}» حذف شد.")
        return redirect(_list_url(self.entity, params))
