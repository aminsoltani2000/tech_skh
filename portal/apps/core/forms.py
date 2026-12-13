"""فرم‌های پایه: فیلتر عمومی لیست‌ها و فرم‌های داشبورد با محدودیت بر اساس نقش."""
from django import forms
from django.contrib.contenttypes.forms import BaseGenericInlineFormSet, generic_inlineformset_factory
from django.core.exceptions import ValidationError

from .models import Attachment, ContactChannel, PublishStatus
from .permissions import EDITABLE_BY_NON_ADMIN, can_change_status, is_admin
from .widgets import JalaliDateInput, JalaliDateTimeInput


# ───────────────────────── فیلتر لیست‌های عمومی ─────────────────────────
class PublicFilterForm(forms.Form):
    """
    فرم GET برای جستجو/فیلتر/مرتب‌سازی. مقدار نامعتبر هرگز خطا نمی‌دهد؛ فقط نادیده گرفته می‌شود.
    مرتب‌سازی فقط از فهرست مجاز (sort_choices) پذیرفته می‌شود، نه ورودی خام کاربر.
    """

    q = forms.CharField(label="جستجو", required=False, max_length=100)

    LABELS = {
        "category": "دسته", "priority": "اولویت", "date_from": "از تاریخ", "date_to": "تا تاریخ", "phase": "وضعیت",
        "stage": "مقطع", "level": "سطح اجرا", "resource_type": "نوع محتوا", "course": "درس", "grade": "پایه",
        "study_field": "رشته", "resource_kind": "نوع منبع", "question_type": "نوع سؤال", "difficulty": "دشواری",
        "festival_type": "نوع", "year": "سال تحصیلی (شروع)", "active": "وضعیت فعالیت",
    }

    def __init__(self, data=None, *, sort_choices=(), **kwargs):
        super().__init__(data, **kwargs)
        for name, field in self.fields.items():
            if name in self.LABELS:
                field.label = self.LABELS[name]
            if isinstance(field, forms.DateField):
                field.widget = JalaliDateInput(attrs={"data-years-before": "8", "data-years-after": "1"})
        if sort_choices:
            self.fields["sort"] = forms.ChoiceField(label="مرتب‌سازی", required=False, choices=sort_choices)

    def clean_q(self):
        from .utils import normalize_fa

        return normalize_fa(self.cleaned_data.get("q"))

    def valid_values(self):
        """فقط مقدارهای معتبر و غیرخالی."""
        self.is_valid()
        return {k: v for k, v in self.cleaned_data.items() if v not in (None, "", [], ())}


class UnitFilterMixin(forms.Form):
    """فیلتر پنهان «دبیرخانه/گروه» برای لینک «مشاهدهٔ همه» در صفحهٔ دبیرخانه‌ها و گروه‌ها (بدون Query رندر)."""

    organization = forms.CharField(required=False, widget=forms.HiddenInput, max_length=180)
    group = forms.CharField(required=False, widget=forms.HiddenInput, max_length=180)


UNIT_LOOKUPS = {"organization": "organizations__slug", "group": "groups__slug"}


# ───────────────────────── فرم‌های داشبورد ─────────────────────────
ADMIN_ONLY_FIELDS = ("is_featured", "is_pinned", "published_at", "visibility")
_SELECT_RELATED = {"Course": ("stage",), "Grade": ("stage",), "Chapter": ("course",), "Group": ("stage",)}


class RoleAwareModelForm(forms.ModelForm):
    """
    ModelForm پایه برای داشبورد (ضد Mass-Assignment):
    * فیلدهای صریح در Meta.fields (هرگز __all__).
    * غیرمدیر: فیلدهای حساس حذف می‌شود، وضعیت فقط «پیش‌نویس/در انتظار تأیید»، اسلاگ پس از ایجاد قفل.
    * همکار: انتخاب گروه آزاد است (محدودیتی بین گروه‌های درسی نیست).
    * Queryهای گزینه‌ها با select_related ساخته می‌شود تا رندر انتخابگرها N+1 نزند.
    """

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self._new_course_spec = None
        self._add_manual_entry_fields()
        privileged = can_change_status(user)  # مدیر یا همکارِ دارای «انتشار مستقیم»
        if not privileged:
            for name in ADMIN_ONLY_FIELDS:
                self.fields.pop(name, None)
            if "status" in self.fields:
                self.fields["status"].choices = [
                    c for c in PublishStatus.choices if c[0] in EDITABLE_BY_NON_ADMIN
                ]
            if "slug" in self.fields and self.instance.pk:
                self.fields["slug"].disabled = True
        for field in self.fields.values():
            qs = getattr(field, "queryset", None)
            if qs is not None:
                related = _SELECT_RELATED.get(qs.model.__name__)
                if related:
                    field.queryset = qs.select_related(*related)
            if isinstance(field, forms.DateTimeField):
                field.widget = JalaliDateTimeInput()
                field.input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]
            elif isinstance(field, forms.DateField):
                field.widget = JalaliDateInput()

    # ───────── ورود دستی (بدون نیاز به ثبت قبلی توسط مدیر): نویسنده، برچسب، درس ─────────
    def _insert_after(self, anchor, *names):
        """فیلدهای تازه را درست زیر فیلد مرجع می‌چیند (نه ته فرم)."""
        order = [n for n in self.fields if n not in names]
        i = order.index(anchor) + 1 if anchor in order else len(order)
        self.order_fields(order[:i] + list(names) + order[i:])

    def _add_manual_entry_fields(self):
        from apps.curriculum.models import Course, Stage

        if "author" in self.fields:
            self.fields["author"].empty_label = "— انتخاب از فهرست —"
            self.fields["author_new"] = forms.CharField(
                label="یا نویسندهٔ جدید", required=False, max_length=200,
                help_text="اگر در فهرست نیست، نام و نام خانوادگی را اینجا بنویسید (مثلاً: علی رضایی). "
                          "اگر پر شود، جایگزین انتخاب بالا می‌شود.",
            )
            self._insert_after("author", "author_new")
        if "tags" in self.fields:
            self.fields["tags_new"] = forms.CharField(
                label="برچسب‌های جدید", required=False, max_length=300,
                help_text="با ویرگول (، یا ,) از هم جدا کنید؛ برچسب تکراری ساخته نمی‌شود.",
            )
            self._insert_after("tags", "tags_new")

        course_field = self.fields.get("course")
        many_field = self.fields.get("courses")
        is_course_fk = course_field is not None and getattr(course_field, "queryset", None) is not None \
            and course_field.queryset.model is Course
        is_course_m2m = many_field is not None and getattr(many_field, "queryset", None) is not None \
            and many_field.queryset.model is Course
        self._course_fk = is_course_fk
        self._course_m2m = is_course_m2m
        if is_course_fk or is_course_m2m:
            anchor = "course" if is_course_fk else "courses"
            self._course_was_required = bool(is_course_fk and course_field.required)
            if is_course_fk:
                course_field.required = False  # «یا درس جدید» جای انتخاب را می‌گیرد؛ الزام در clean() بررسی می‌شود
                course_field.empty_label = "— انتخاب از فهرست —"
            new_fields = ["course_new"]
            self.fields["course_new"] = forms.CharField(
                label="یا درس جدید", required=False, max_length=150,
                help_text="اگر درس در فهرست نیست، نامش را اینجا بنویسید؛ در مقطعِ مربوط ساخته می‌شود. "
                          "اگر پر شود، جایگزین انتخاب بالا می‌شود.",
            )
            if "stage" not in self.fields:  # فرم گروه خودش «مقطع» دارد
                self.fields["course_new_stage"] = forms.ModelChoiceField(
                    Stage.objects.filter(is_active=True).order_by("order", "name"), required=False,
                    label="مقطعِ درس جدید", empty_label="— همان مقطعِ پایه/مقطع انتخاب‌شده —",
                    help_text="اگر بالا پایه یا (فقط یک) مقطع را انتخاب کرده‌اید، نیازی به انتخاب نیست.",
                )
                new_fields.append("course_new_stage")
            self._insert_after(anchor, *new_fields)

        # فصل / مبحث / سال تحصیلی: فهرستی در کار نیست؛ کاربر خودش تایپ می‌کند (درس همچنان از فهرست پیشنهادی انتخاب می‌شود)
        inst = self.instance
        if is_course_fk and "chapter" in self.fields:
            del self.fields["chapter"]
            self.fields["chapter_new"] = forms.CharField(
                label="فصل", required=False, max_length=200,
                help_text="عنوان فصل را بنویسید؛ مثلاً «فصل ۱ — مولکول‌ها در خدمت تندرستی». اگر چند فصل است، همین‌جا با «و» بنویسید.",
                initial=inst.chapter.title if inst.pk and inst.chapter_id else "",
            )
            self._insert_after("grade" if "grade" in self.fields else "course", "chapter_new")
        if is_course_fk and "topic" in self.fields:
            del self.fields["topic"]
            self.fields["topic_new"] = forms.CharField(
                label="مبحث", required=False, max_length=200,
                help_text="اختیاری؛ عنوان مبحث را بنویسید (برای ثبت مبحث، فصل هم لازم است).",
                initial=inst.topic.title if inst.pk and inst.topic_id else "",
            )
            self._insert_after("chapter_new" if "chapter_new" in self.fields else "course", "topic_new")
        if "academic_year" in self.fields:
            del self.fields["academic_year"]
            self.fields["academic_year_new"] = forms.CharField(
                label="سال تحصیلی", required=False, max_length=20,
                help_text="سال شروع را بنویسید؛ مثلاً ۱۴۰۵ یا ۱۴۰۵-۱۴۰۶.",
                initial=f"{inst.academic_year.start_year}-{inst.academic_year.end_year}" if inst.pk and inst.academic_year_id else "",
            )
            self._insert_after("topic_new" if "topic_new" in self.fields else "course", "academic_year_new")

    def clean(self):
        cleaned = super().clean()
        # نویسنده: نام تایپ‌شده باید «نام و نام‌خانوادگی» باشد
        if "author_new" in self.fields:
            from apps.people.services import NAME_MAX, split_full_name

            raw = cleaned.get("author_new")
            if raw:
                parts = split_full_name(raw)
                if not parts:
                    self.add_error("author_new", "نام و نام خانوادگی را با یک فاصله بنویسید (مثلاً: علی رضایی).")
                elif len(parts[0]) > NAME_MAX or len(parts[1]) > NAME_MAX:
                    self.add_error("author_new", "نام بیش از حد طولانی است.")
        # درس دستی
        if getattr(self, "_course_fk", False) or getattr(self, "_course_m2m", False):
            self._clean_manual_course(cleaned)
        self._clean_manual_curriculum(cleaned)
        return cleaned

    def _clean_manual_curriculum(self, cleaned):
        """فصل/مبحث/سال تحصیلیِ تایپ‌شده را اعتبارسنجی می‌کند (ساختنشان در save() انجام می‌شود)."""
        import re

        from .utils import normalize_fa

        def clean_title(key):
            return " ".join(normalize_fa(cleaned.get(key)).split())

        self._new_chapter = clean_title("chapter_new") if "chapter_new" in self.fields else ""
        self._new_topic = clean_title("topic_new") if "topic_new" in self.fields else ""
        if self._new_chapter or self._new_topic:
            if not (cleaned.get("course") or self._new_course_spec):
                self.add_error("chapter_new" if self._new_chapter else "topic_new",
                               "برای ثبت فصل/مبحث، اول درس را انتخاب کنید (یا نام درس جدید را بنویسید).")
            elif self._new_topic and not self._new_chapter:
                self.add_error("topic_new", "برای ثبت مبحث، فصل را هم بنویسید.")
        self._new_year = None
        raw = normalize_fa(cleaned.get("academic_year_new")) if "academic_year_new" in self.fields else ""
        if raw:
            digits = raw.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
            m = re.fullmatch(r"(\d{4})(?:\s*[-/–]\s*(\d{4}))?", digits)
            if not m or not 1300 <= int(m.group(1)) <= 1500 or (m.group(2) and int(m.group(2)) != int(m.group(1)) + 1):
                self.add_error("academic_year_new", "سال تحصیلی را مثل ۱۴۰۶ یا ۱۴۰۶-۱۴۰۷ بنویسید.")
            else:
                self._new_year = int(m.group(1))
        # فصل/مبحث از روی متن تایپ‌شده در save() ساخته می‌شوند؛ مقدار قدیمیِ روی شیء نباید با اعتبارسنجی مدل (تطابق فصل با درس) تداخل کند
        if "chapter_new" in self.fields:
            self.instance.chapter = None
        if "topic_new" in self.fields:
            self.instance.topic = None

    def _clean_manual_course(self, cleaned):
        from apps.curriculum.models import Stage

        from .utils import normalize_fa

        name = " ".join(normalize_fa(cleaned.get("course_new")).split())
        if not name:
            if self._course_fk and self._course_was_required and not cleaned.get("course") \
                    and "course" not in self.errors:
                self.add_error("course", "یک درس انتخاب کنید؛ اگر در فهرست نیست، نام درس جدید را بنویسید.")
            return
        stage = cleaned.get("course_new_stage")
        if stage is None and isinstance(cleaned.get("stage"), Stage):  # فرم گروه
            stage = cleaned["stage"]
        if stage is None and cleaned.get("grade") is not None:
            stage = cleaned["grade"].stage
        if stage is None and self._course_m2m:
            picked = cleaned.get("stages")
            if picked is not None and len(picked) == 1:
                stage = picked[0]
        if stage is None:
            self.add_error("course_new_stage" if "course_new_stage" in self.fields else "course_new",
                           "مقطعِ این درس را مشخص کنید (پایه یا مقطع را انتخاب کنید).")
            return
        grade = cleaned.get("grade")
        if grade is not None and grade.stage_id != stage.pk:
            self.add_error("course_new_stage" if "course_new_stage" in self.fields else "course_new",
                           "مقطع درس جدید با پایهٔ انتخاب‌شده نمی‌خواند.")
            return
        # فصل/مبحثِ انتخاب‌شده باید به همین درس تعلق داشته باشد (درس تازه فصل ندارد)
        from apps.curriculum.models import Course

        target = Course.objects.filter(stage=stage, name=name).first()
        chapter, topic = cleaned.get("chapter"), cleaned.get("topic")
        if (chapter is not None and (target is None or chapter.course_id != target.pk)) or (
            topic is not None and (target is None or topic.chapter.course_id != target.pk)
        ):
            self.add_error("chapter" if chapter is not None else "topic",
                           "فصل/مبحث انتخاب‌شده به درس جدید تعلق ندارد؛ آن را خالی بگذارید.")
            return
        self._new_course_spec = (name, stage)

    def _make_manual_course(self):
        """درس تایپ‌شده را می‌سازد (یا اگر در همان مقطع هست، همان را برمی‌گرداند)."""
        from django.db.models import Max

        from apps.curriculum.models import Course

        name, stage = self._new_course_spec
        course = Course.objects.filter(stage=stage, name=name).first()
        if course is None:
            top = Course.objects.filter(stage=stage).aggregate(m=Max("order"))["m"]
            course = Course.objects.create(stage=stage, name=name, order=(top + 1) if top is not None else 0)
        return course

    def save(self, commit=True):
        if not self.errors:  # فقط وقتی فرم معتبر است چیزی در دیتابیس ساخته شود
            if self.cleaned_data.get("author_new"):
                from apps.people.services import get_or_create_person, split_full_name

                self.instance.author = get_or_create_person(*split_full_name(self.cleaned_data["author_new"]))
            if self._new_course_spec and getattr(self, "_course_fk", False):
                self.instance.course = self._make_manual_course()
            self._make_manual_curriculum()
        return super().save(commit)

    def _make_manual_curriculum(self):
        """فصل، مبحث و سال تحصیلیِ تایپ‌شده را می‌سازد (یا اگر قبلاً هست، همان را برمی‌گرداند)."""
        from django.db.models import Max

        from apps.curriculum.models import Chapter, Topic

        from .models import AcademicYear

        inst = self.instance
        if "chapter_new" in self.fields and not self._new_chapter:
            inst.chapter = None
        if "topic_new" in self.fields and not (self._new_topic and self._new_chapter):
            inst.topic = None
        if "academic_year_new" in self.fields and not self._new_year:
            inst.academic_year = None
        if getattr(self, "_new_chapter", ""):
            chapter = Chapter.objects.filter(course=inst.course, title=self._new_chapter).first()
            if chapter is None:
                top = Chapter.objects.filter(course=inst.course).aggregate(m=Max("order"))["m"]
                chapter = Chapter.objects.create(
                    course=inst.course, grade=getattr(inst, "grade", None), title=self._new_chapter,
                    order=(top + 1) if top is not None else 0,
                )
            inst.chapter = chapter
        if getattr(self, "_new_topic", ""):
            chapter = inst.chapter
            topic = Topic.objects.filter(chapter=chapter, title=self._new_topic).first()
            if topic is None:
                top = Topic.objects.filter(chapter=chapter).aggregate(m=Max("order"))["m"]
                topic = Topic.objects.create(chapter=chapter, title=self._new_topic, order=(top + 1) if top is not None else 0)
            inst.topic = topic
        if getattr(self, "_new_year", None):
            inst.academic_year, _ = AcademicYear.objects.get_or_create(start_year=self._new_year)

    def _save_m2m(self):
        super()._save_m2m()
        if "tags_new" in self.fields and self.cleaned_data.get("tags_new"):
            import re

            from .models import Tag
            from .utils import normalize_fa

            seen = set()
            for raw in re.split(r"[,،\n]", self.cleaned_data["tags_new"]):
                name = " ".join(normalize_fa(raw).split())[:60]
                if not name or name in seen:
                    continue
                seen.add(name)
                tag = Tag.objects.filter(name=name).first() or Tag.objects.create(name=name)
                self.instance.tags.add(tag)
        if self._new_course_spec and getattr(self, "_course_m2m", False):
            self.instance.courses.add(self._make_manual_course())

    def clean_slug(self):
        slug = self.cleaned_data.get("slug")
        model = type(self.instance)
        if slug and any(f.name == "deleted_at" for f in model._meta.get_fields()):
            clash = model._base_manager.filter(slug=slug, deleted_at__isnull=False).exclude(pk=self.instance.pk).first()
            if clash:
                raise ValidationError(
                    "این نشانی در اختیار یک مورد حذف‌شده («%(t)s») است که در سطل زباله مانده. "
                    "آن را از «سطل زباله» بازیابی یا برای همیشه حذف کنید، یا نشانی دیگری بنویسید.",
                    params={"t": str(clash)[:60]}, code="slug_in_trash",
                )
        return slug

    def clean_status(self):
        status = self.cleaned_data.get("status")
        if not can_change_status(self.user) and status not in EDITABLE_BY_NON_ADMIN:
            raise ValidationError("فقط مدیر (یا همکار دارای «انتشار مستقیم») می‌تواند محتوا را منتشر یا بایگانی کند.")
        return status


# ───────────────────────── Formsetهای مشترک ─────────────────────────
class AttachmentFormSetBase(BaseGenericInlineFormSet):
    def clean(self):
        super().clean()
        primaries = [
            f for f in self.forms
            if f.cleaned_data and not f.cleaned_data.get("DELETE") and f.cleaned_data.get("is_primary")
        ]
        if len(primaries) > 1:
            raise ValidationError("فقط یک پیوست می‌تواند «فایل اصلی» باشد.")
        live = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(live) > 20:
            raise ValidationError("حداکثر ۲۰ پیوست برای هر مورد مجاز است.")


AttachmentFormSet = generic_inlineformset_factory(
    Attachment,
    form=forms.modelform_factory(
        Attachment, fields=("kind", "role", "title", "caption", "file", "external_url", "is_primary", "is_public", "order")
    ),
    formset=AttachmentFormSetBase,
    extra=1,
    can_delete=True,
)

ContactChannelFormSet = generic_inlineformset_factory(
    ContactChannel,
    fields=("channel_type", "value", "label", "is_public", "order"),
    extra=1,
    can_delete=True,
)


class StaticPageForm(RoleAwareModelForm):
    class Meta:
        from .models import StaticPage as _Page

        model = _Page
        fields = ["title", "slug", "lead", "body", "meta_description", "status", "visibility", "published_at"]
