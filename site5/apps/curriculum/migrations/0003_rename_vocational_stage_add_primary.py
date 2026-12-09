"""
«فنی‌وحرفه‌ای و کاردانش» ← «هنرستان» و افزودن مقطع «ابتدایی» (پایه‌های اول تا ششم و دروس پایه).

فقط روی دیتابیس‌های موجود اثر دارد؛ نصب تازه همین را از `seed_initial_data` می‌گیرد.
اسلاگ مقطع هنرستان عمداً تغییر نمی‌کند (technical-vocational) تا آدرس‌ها و لینک‌های قبلی نشکنند.
گروه‌های درسی مقطع ابتدایی را بعد از migrate با `python manage.py seed_initial_data` بسازید (idempotent است).
"""
from django.db import migrations
from django.db.models import F

OLD_NAME, NEW_NAME = "فنی‌وحرفه‌ای و کاردانش", "هنرستان"
PRIMARY = "ابتدایی"
GRADES = [("اول", "grade-1"), ("دوم", "grade-2"), ("سوم", "grade-3"), ("چهارم", "grade-4"), ("پنجم", "grade-5"),
          ("ششم", "grade-6")]
COURSES = [
    ("فارسی", "persian"), ("ریاضی", "mathematics"), ("علوم تجربی", "science"), ("مطالعات اجتماعی", "social-studies"),
    ("هدیه‌های آسمانی", "heavenly-gifts"), ("قرآن", "quran"), ("هنر", "art"), ("کار و فناوری", "work-and-technology"),
    ("تربیت بدنی", "physical-education"),
]


def forwards(apps, schema_editor):
    Stage = apps.get_model("curriculum", "Stage")
    Grade = apps.get_model("curriculum", "Grade")
    Course = apps.get_model("curriculum", "Course")
    MenuItem = apps.get_model("core", "MenuItem")

    if not Stage.objects.exists():  # دیتابیس تازه: همه‌چیز از seed_initial_data می‌آید
        return
    old = Stage.objects.filter(name=OLD_NAME).first()
    if old and not Stage.objects.filter(name=NEW_NAME).exists():
        old.name = NEW_NAME
        old.save(update_fields=["name"])
        MenuItem.objects.filter(title=OLD_NAME, parent__isnull=False).update(title=NEW_NAME)

    if Stage.objects.filter(name=PRIMARY).exists():
        return
    Stage.objects.update(order=F("order") + 1)  # «ابتدایی» اول فهرست قرار بگیرد
    slug = "primary" if not Stage.objects.filter(slug="primary").exists() else "primary-stage"
    stage = Stage.objects.create(name=PRIMARY, slug=slug, order=0, is_active=True)
    for i, (name, gslug) in enumerate(GRADES):
        Grade.objects.create(stage=stage, name=name, slug=gslug, order=i)
    for i, (name, cslug) in enumerate(COURSES):
        Course.objects.create(stage=stage, name=name, slug=cslug, order=i, is_active=True)

    teachers = MenuItem.objects.filter(title="آموزش معلمان", parent__isnull=True, menu__key="main").first()
    if teachers:
        MenuItem.objects.filter(parent=teachers).update(order=F("order") + 1)
        MenuItem.objects.create(menu=teachers.menu, parent=teachers, title=PRIMARY, order=0,
                                url=f"{teachers.url}?stage={slug}")


class Migration(migrations.Migration):

    dependencies = [
        ("curriculum", "0002_grade_slug_alter_course_slug_alter_stage_slug_and_more"),
        ("core", "0003_staticpage"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
