import apps.core.fields
from django.db import migrations, models
from django.utils.html import strip_tags
from django.utils.text import Truncator


def backfill_title(apps, schema_editor):
    """سؤال‌های قبلی عنوان نداشتند: عنوان = چکیدهٔ صورت سؤال (بعداً از داشبورد قابل ویرایش است)."""
    Question = apps.get_model("question_bank", "Question")
    for q in Question.objects.filter(title="").iterator():
        text = " ".join(strip_tags(q.text or "").split())
        q.title = Truncator(text).chars(120) if text else f"سؤال {q.pk}"
        q.save(update_fields=["title"])


class Migration(migrations.Migration):

    dependencies = [
        ("question_bank", "0002_question_deleted_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="question",
            name="title",
            field=models.CharField(default="", help_text="مثلاً «نمونه سؤال شیمی یازدهم تجربی فصل ۱ و ۲ و ۳». مقطع، پایه، رشته و درس زیر عنوان خودکار نمایش داده می‌شود.", max_length=255, verbose_name="عنوان"),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="question",
            name="summary",
            field=models.TextField(blank=True, max_length=1000, verbose_name="توضیحات"),
        ),
        migrations.AddField(
            model_name="question",
            name="view_count",
            field=models.PositiveIntegerField(default=0, editable=False, verbose_name="تعداد بازدید"),
        ),
        migrations.AlterField(
            model_name="question",
            name="text",
            field=apps.core.fields.RichTextField(blank=True, verbose_name="صورت سؤال / متن کامل"),
        ),
        migrations.AddIndex(
            model_name="question",
            index=models.Index(fields=["-view_count"], name="question_ba_view_co_f83a04_idx"),
        ),
        migrations.RunPython(backfill_title, migrations.RunPython.noop),
    ]
