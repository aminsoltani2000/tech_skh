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
    visible_roles: tuple = ()
    create_roles: tuple = ()
    extra_validation: object = None  # fn(form, formsets) → ValidationError
    limited_form_class: type = None  # فرم غیرمدیر (اختیاری)
    limited_formsets: list = None

    @property
    def url_name(self):
        return self.key.replace("-", "_")


REGISTRY = {}


def register(module):
    REGISTRY[module.key] = module
    return module
