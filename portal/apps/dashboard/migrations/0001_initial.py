from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="DailyTraffic",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(unique=True, verbose_name="روز")),
                ("views", models.PositiveIntegerField(default=0, verbose_name="بازدید صفحه")),
                ("visitors", models.PositiveIntegerField(default=0, verbose_name="بازدیدکنندهٔ یکتا")),
            ],
            options={"verbose_name": "ترافیک روزانه", "verbose_name_plural": "ترافیک روزانه", "ordering": ["-date"]},
        ),
        migrations.CreateModel(
            name="DailyVisitor",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(db_index=True, verbose_name="روز")),
                ("visitor", models.CharField(max_length=32, verbose_name="شناسهٔ ناشناس")),
            ],
            options={"verbose_name": "بازدیدکنندهٔ روزانه", "verbose_name_plural": "بازدیدکنندگان روزانه"},
        ),
        migrations.CreateModel(
            name="PageHitDaily",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField(db_index=True, verbose_name="روز")),
                ("path", models.CharField(max_length=200, verbose_name="نشانی")),
                ("count", models.PositiveIntegerField(default=0, verbose_name="تعداد")),
            ],
            options={"verbose_name": "بازدید صفحه در روز", "verbose_name_plural": "بازدید صفحه‌ها در روز"},
        ),
        migrations.AddConstraint(
            model_name="dailyvisitor",
            constraint=models.UniqueConstraint(fields=("date", "visitor"), name="unique_daily_visitor"),
        ),
        migrations.AddConstraint(
            model_name="pagehitdaily",
            constraint=models.UniqueConstraint(fields=("date", "path"), name="unique_daily_page_hit"),
        ),
    ]
