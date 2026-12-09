from django.db import migrations, models

# بخش‌های محتوایی که نویسنده/سرگروه قبلاً داشتند (رفتار قبلی حفظ می‌شود)
CONTENT = ["news", "webinars", "teacher-resources", "educational-content", "question-bank", "festivals", "reports"]


def forwards(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    for u in User.objects.filter(role__in=["author", "group_head"]):
        perms = list(CONTENT)
        title = ""
        if u.role == "group_head":
            perms.append("educational-groups")
            title = "سرگروه"
        u.module_perms = perms
        u.title = u.title or title
        u.role = "staff"
        u.save(update_fields=["module_perms", "title", "role"])


def backwards(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    User.objects.filter(role="staff").update(role="author")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_alter_user_role")]

    operations = [
        migrations.AddField(model_name="user", name="title", field=models.CharField(blank=True, help_text="فقط برای نمایش و شناخت؛ مثلاً «سرگروه شیمی» یا «مسئول گواهی». دسترسی را تیک‌ها تعیین می‌کنند.", max_length=100, verbose_name="عنوان / سمت")),
        migrations.AddField(model_name="user", name="module_perms", field=models.JSONField(blank=True, default=list, help_text="کلید بخش‌های داشبورد که این همکار می‌تواند در آن‌ها کار کند (فقط برای «همکار پنل»).", verbose_name="بخش‌های مجاز")),
        migrations.AddField(model_name="user", name="can_publish", field=models.BooleanField(default=False, help_text="اگر روشن باشد، محتوای خودش را بدون تأیید مدیر منتشر می‌کند.", verbose_name="انتشار مستقیم")),
        migrations.AlterField(model_name="user", name="role", field=models.CharField(choices=[("admin", "مدیر سایت"), ("staff", "همکار پنل"), ("viewer", "فقط ورود (قدیمی)")], db_index=True, default="viewer", max_length=10, verbose_name="نقش")),
        migrations.RunPython(forwards, backwards),
    ]
