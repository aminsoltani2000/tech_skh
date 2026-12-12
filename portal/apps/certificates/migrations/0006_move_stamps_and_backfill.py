"""
مرحلهٔ ۲ (فقط داده):
  ۱) مهر داخل هر امضاکننده → یک «مهر و نشان» مستقل (همان فایل، بدون کپی؛ فعال‌بودن و سازنده حفظ می‌شود).
  ۲) در طرح همهٔ قالب‌ها، عنصرهای «مهر» به‌جای signer به stamp وصل می‌شوند تا هیچ قالب قدیمی خراب نشود.
  ۳) شمارهٔ نامهٔ گواهی‌های صادرشدهٔ قبلی (حالت «یک شماره برای همه») ثبت می‌شود تا با تغییر تنظیمات بعدی عوض نشود.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    Signer = apps.get_model("certificates", "Signer")
    Stamp = apps.get_model("certificates", "Stamp")
    CertTemplate = apps.get_model("certificates", "CertTemplate")
    CertProject = apps.get_model("certificates", "CertProject")
    Certificate = apps.get_model("certificates", "Certificate")

    mapping = {}
    for s in Signer.objects.exclude(stamp="").exclude(stamp__isnull=True):
        st = Stamp.objects.create(name=f"مهر {s.name}"[:120], image=s.stamp.name, is_active=s.is_active, created_by_id=s.created_by_id)
        mapping[s.pk] = st.pk

    for t in CertTemplate.objects.all():
        design, changed = [], False
        for el in (t.design or []):
            if isinstance(el, dict) and el.get("type") == "stamp":
                el = dict(el)
                old = el.pop("signer", None)
                el["stamp"] = mapping.get(old)
                changed = True
            design.append(el)
        if changed:
            t.design = design
            t.save(update_fields=["design"])

    for p in CertProject.objects.filter(letter_mode="fixed").exclude(letter_number=""):
        Certificate.objects.filter(project_id=p.pk, letter="").update(letter=p.letter_number)


def backwards(apps, schema_editor):
    """برگشت: مهر مستقل دوباره به امضاکنندهٔ هم‌نام برنمی‌گردد (اطلاعات امضاکننده در مرحلهٔ ۳ پاک شده است)."""


class Migration(migrations.Migration):

    dependencies = [("certificates", "0005_stamp_serialcounter_letter_fields")]
    operations = [migrations.RunPython(forwards, backwards)]
