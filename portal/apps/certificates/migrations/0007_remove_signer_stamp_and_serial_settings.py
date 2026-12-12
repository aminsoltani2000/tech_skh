"""مرحلهٔ ۳: حذف فیلدهای قدیمی (مهر داخل امضاکننده؛ پیشوند و شروع شماره‌گذاری دستی پروژه)."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [("certificates", "0006_move_stamps_and_backfill")]
    operations = [
        migrations.RemoveField(model_name="signer", name="stamp"),
        migrations.RemoveField(model_name="certproject", name="serial_prefix"),
        migrations.RemoveField(model_name="certproject", name="serial_start"),
    ]
