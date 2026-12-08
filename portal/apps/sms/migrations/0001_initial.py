from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="SmsSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("enabled", models.BooleanField(default=False, verbose_name="ورود با پیامک فعال باشد")),
                (
                    "allow_staff_roles",
                    models.BooleanField(default=False, verbose_name="ورود پیامکی برای مدیر، نویسنده و سرگروه هم مجاز باشد"),
                ),
                ("api_key", models.CharField(blank=True, max_length=200, verbose_name="کلید API")),
                (
                    "template_id",
                    models.PositiveIntegerField(blank=True, null=True, verbose_name="شمارهٔ قالب (TemplateId)"),
                ),
                ("code_param", models.CharField(default="Code", max_length=40, verbose_name="نام پارامتر کد در قالب")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخرین تغییر")),
            ],
            options={"verbose_name": "تنظیمات پیامک", "verbose_name_plural": "تنظیمات پیامک"},
        ),
        migrations.CreateModel(
            name="LoginCode",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("phone", models.CharField(db_index=True, max_length=11, verbose_name="شمارهٔ همراه")),
                ("code_hash", models.CharField(max_length=64, verbose_name="هش کد")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="ساخته‌شده")),
                ("expires_at", models.DateTimeField(verbose_name="انقضا")),
                ("attempts", models.PositiveSmallIntegerField(default=0, verbose_name="تلاش‌های نادرست")),
                ("consumed", models.BooleanField(default=False, verbose_name="مصرف‌شده")),
            ],
            options={"verbose_name": "کد ورود", "verbose_name_plural": "کدهای ورود", "ordering": ["-created_at"]},
        ),
    ]
