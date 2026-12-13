"""منوی اصلی: «سؤالات و محتوا» (با دو زیرمنو)، «دریافت گواهی»؛ حذف «درباره ما» و «ارتباط با ما» (به پابرگ رفتند)."""
from django.db import migrations

GROUP_TITLE = "سؤالات و محتوا"


def restructure(apps, schema_editor):
    Menu = apps.get_model("core", "Menu")
    MenuItem = apps.get_model("core", "MenuItem")
    menu = Menu.objects.filter(key="main").first()
    if menu is None:  # نصب تازه: seed_initial_data خودش ساختار جدید را می‌سازد
        return
    items = MenuItem.objects.filter(menu=menu)
    top = items.filter(parent__isnull=True)

    # ۱) «درباره ما» و «ارتباط با ما» از منوی بالا برداشته می‌شوند (در پابرگ هستند)
    top.filter(url__in=["/about/", "/contact/"]).delete()

    # ۲) «سؤالات و محتوا» با زیرمنوهای «بانک سؤالات» و «تولید محتوا»
    group = top.filter(title=GROUP_TITLE).first()
    bank = top.filter(url="/question-bank/").first()
    content = top.filter(url="/educational-content/").first()
    if group is None:
        anchor = content or bank
        group = MenuItem.objects.create(
            menu=menu, title=GROUP_TITLE, url="#", order=anchor.order if anchor else 99,
        )
    if bank is None:
        bank = MenuItem(menu=menu, url="/question-bank/")
    if content is None:
        content = MenuItem(menu=menu, url="/educational-content/")
    for order, (obj, title) in enumerate(((bank, "بانک سؤالات"), (content, "تولید محتوا"))):
        obj.title, obj.parent, obj.order, obj.is_active = title, group, order, True
        obj.save()

    # ۳) «دریافت گواهی»
    if not items.filter(url="/certificates/my/", parent__isnull=True).exists():
        MenuItem.objects.create(menu=menu, title="دریافت گواهی", url="/certificates/my/", order=98)

    # ۴) ترتیب دوباره و پیوسته (آخرین آیتم‌های سطح اول: جشنواره‌ها، دریافت گواهی)
    for i, it in enumerate(MenuItem.objects.filter(menu=menu, parent__isnull=True).order_by("order", "id")):
        if it.order != i:
            it.order = i
            it.save(update_fields=["order"])


class Migration(migrations.Migration):
    dependencies = [("core", "0003_staticpage")]
    operations = [migrations.RunPython(restructure, migrations.RunPython.noop)]
