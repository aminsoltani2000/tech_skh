from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("question_bank", "0003_question_title_summary_view_count")]

    operations = [
        migrations.AlterField(
            model_name="question",
            name="question_type",
            field=models.CharField(
                choices=[("file", "فایل نمونه سؤال"), ("mcq", "چهارگزینه‌ای / چندگزینه‌ای"), ("true_false", "درست / نادرست"),
                         ("short", "کوتاه‌پاسخ"), ("descriptive", "تشریحی"), ("fill_blank", "جای‌خالی"), ("matching", "جورکردنی")],
                db_index=True, default="file", max_length=12, verbose_name="نوع سؤال"),
        ),
    ]
