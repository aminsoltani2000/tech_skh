"""مرحلهٔ ۱: ساختارهای تازه (مهر و نشان، شمارندهٔ شمارهٔ گواهی، سریال شمارهٔ نامه). هنوز چیزی حذف نمی‌شود."""
import apps.core.utils
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("certificates", "0004_letter_number_ready_templates"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Stamp",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="تاریخ ایجاد")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخرین ویرایش")),
                ("name", models.CharField(help_text="مثلاً «مهر اداره‌کل» یا «آرم آموزش‌وپرورش»", max_length=120, verbose_name="نام مهر / نشان")),
                ("image", models.ImageField(upload_to=apps.core.utils.upload_to_uuid, verbose_name="تصویر مهر / نشان")),
                ("is_active", models.BooleanField(default=True, verbose_name="فعال")),
                ("created_by", models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "مهر و نشان", "verbose_name_plural": "مهر و نشان‌ها", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="SerialCounter",
            fields=[
                ("prefix", models.CharField(max_length=40, primary_key=True, serialize=False)),
                ("last", models.PositiveIntegerField(default=0)),
            ],
        ),
        migrations.AddField(
            model_name="certificate",
            name="letter",
            field=models.CharField(blank=True, max_length=80, verbose_name="شمارهٔ نامه (ثبت‌شده)"),
        ),
        migrations.AddField(
            model_name="certificate",
            name="letter_seq",
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name="سریال نامه (عددی)"),
        ),
        migrations.AddField(
            model_name="certproject",
            name="letter_serial",
            field=models.CharField(blank=True, help_text="فقط رقم. اگر پر باشد، شمارهٔ نامه به شکل «شماره/سریال» چاپ می‌شود (مثلاً ۵۵۶۵۷۵/۲۱).", max_length=12, verbose_name="سریال نامه"),
        ),
        migrations.AddField(
            model_name="certproject",
            name="letter_serial_increment",
            field=models.BooleanField(default=False, help_text="گواهی اول ۵۵۶۵۷۵/۲۱، دوم ۵۵۶۵۷۵/۲۲ و همین‌طور ادامه.", verbose_name="سریال برای هر گواهی یکی زیاد شود"),
        ),
        migrations.AlterField(
            model_name="certproject",
            name="letter_mode",
            field=models.CharField(choices=[("fixed", "شماره و سریال (دستی)"), ("column", "از ستون اکسل"), ("serial", "همان شمارهٔ گواهی")], default="fixed", max_length=8, verbose_name="روش شمارهٔ نامه"),
        ),
        migrations.AlterField(
            model_name="certproject",
            name="letter_number",
            field=models.CharField(blank=True, help_text="حالت «شماره و سریال»: خود شماره؛ حالت «از ستون اکسل»: نام ستون؛ حالت «همان شمارهٔ گواهی»: بدون استفاده.", max_length=60, verbose_name="شمارهٔ نامه"),
        ),
    ]
