from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("certificates", "0003_participant_global_lookup_idx"),
    ]

    operations = [
        migrations.AddField(
            model_name="certproject",
            name="letter_mode",
            field=models.CharField(
                choices=[("fixed", "یک شماره برای همه"), ("column", "از ستون اکسل"), ("serial", "ترتیبی خودکار")],
                default="fixed", max_length=8, verbose_name="روش شمارهٔ نامه"),
        ),
        migrations.AddField(
            model_name="certproject",
            name="letter_number",
            field=models.CharField(
                blank=True, max_length=60, verbose_name="شمارهٔ نامه",
                help_text="حالت «یک شماره برای همه»: خود شماره؛ حالت «از ستون اکسل»: نام ستون؛ حالت «ترتیبی»: بدون استفاده."),
        ),
        migrations.AddField(
            model_name="certtemplate",
            name="is_ready",
            field=models.BooleanField(default=False, verbose_name="قالب آماده"),
        ),
    ]
