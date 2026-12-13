"""منوی اصلی: گروه «بانک سوال و محتوا» (بانک سؤالات + محتوای آموزشی) و انتقال «وبینارها» به زیرمنوی «آموزش معلمان» با یک خط جداکننده."""
from django.db import migrations, models
from django.db.models import Max

OLD_GROUP, NEW_GROUP = "سؤالات و محتوا", "بانک سوال و محتوا"


def restructure(apps, schema_editor):
    Menu = apps.get_model("core", "Menu")
    MenuItem = apps.get_model("core", "MenuItem")
    menu = Menu.objects.filter(key="main").first()
    if menu is None:  # نصب تازه: seed_initial_data خودش ساختار جدید را می‌سازد
        return
    items = MenuItem.objects.filter(menu=menu)
    top = items.filter(parent__isnull=True)

    # ۱) نام گروه و گزینه‌های آن
    bank = items.filter(url="/question-bank/").first()
    group = bank.parent if bank is not None and bank.parent_id else top.filter(title__in=[OLD_GROUP, NEW_GROUP]).first()
    if group is not None and group.title != NEW_GROUP:
        group.title = NEW_GROUP
        group.save(update_fields=["title"])
    items.filter(url="/educational-content/", title="تولید محتوا").update(title="محتوای آموزشی")

    # ۲) «وبینارها» می‌رود زیر «آموزش معلمان»، بعد از زیرمنوهای فعلی و با خط جداکننده
    teachers = top.filter(url="/teacher-resources/").first()
    webinars = top.filter(url="/webinars/").first()
    if teachers is not None and webinars is not None:
        last = items.filter(parent=teachers).aggregate(m=Max("order"))["m"]
        webinars.parent = teachers
        webinars.order = 0 if last is None else last + 1
        webinars.separator_before = last is not None
        webinars.save()

    # ۳) ترتیب پیوستهٔ آیتم‌های سطح اول
    for i, it in enumerate(MenuItem.objects.filter(menu=menu, parent__isnull=True).order_by("order", "id")):
        if it.order != i:
            it.order = i
            it.save(update_fields=["order"])


class Migration(migrations.Migration):
    dependencies = [("core", "0004_restructure_main_menu")]
    operations = [
        migrations.AddField(
            model_name="menuitem",
            name="separator_before",
            field=models.BooleanField(
                default=False, verbose_name="خط جداکننده بالای این آیتم",
                help_text="فقط برای زیرمنوها: یک خط، این آیتم را از آیتم‌های بالاترش جدا می‌کند.",
            ),
        ),
        migrations.RunPython(restructure, migrations.RunPython.noop),
    ]
