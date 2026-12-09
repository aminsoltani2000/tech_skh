"""
ثبت ماژول‌های داشبورد. افزودن یک ماژول جدید = یک فایل `dashboard.py` در اپ مربوطه با register(Module(...)).
CRUD، مجوزها، صفحه‌بندی، آدرس‌ها و قالب‌ها خودکار ساخته می‌شوند.
"""
from dataclasses import dataclass, field


@dataclass
class Module:
    key: str                         # بخش آدرس: /dashboard/<key>/
    model: type
    title: str
    form_class: type
    formsets: list = field(default_factory=list)          # [(نام، کلاس FormSet)]
    search_fields: tuple = ()
    select_related: tuple = ()
    scope: str = "content"           # content | group | admin  (قواعد در core/permissions.py)
    perm_label: str = ""             # برچسب تیک دسترسی در فرم کاربر (خالی = همان title)
    extra_validation: object = None  # fn(form, formsets) → ValidationError
    limited_form_class: type = None  # فرم غیرمدیر (اختیاری)
    limited_formsets: list = None

    @property
    def assignable(self):
        """آیا مدیر می‌تواند این بخش را با تیک به همکار بدهد؟ (بخش‌های scope=admin فقط مدیر)"""
        return self.scope != "admin"

    @property
    def permission_label(self):
        return self.perm_label or self.title

    @property
    def url_name(self):
        return self.key.replace("-", "_")


REGISTRY = {}


def register(module):
    REGISTRY[module.key] = module
    return module


def assignable_modules():
    """بخش‌هایی که در فرم کاربر تیک می‌خورند. ماژول تازه (مثلاً گواهی) با register خودکار اینجا می‌آید."""
    return [m for m in REGISTRY.values() if m.assignable]
