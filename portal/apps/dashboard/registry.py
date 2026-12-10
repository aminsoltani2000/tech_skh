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
    """بخش‌های CRUD که در فرم کاربر تیک می‌خورند (ماژول تازه با register خودکار اینجا می‌آید)."""
    return [m for m in REGISTRY.values() if m.assignable]


# بخش‌هایی که صفحه‌های اختصاصی خودشان را دارند (CRUD خودکار نمی‌خواهند) ولی تیک دسترسی دارند؛ مثل «گواهی».
EXTRA_PERMS = {}


def register_extra_perm(key, label):
    """تیک دسترسی برای بخشی که در REGISTRY نیست (در ready() همان اپ صدا زده می‌شود)."""
    EXTRA_PERMS[key] = label


def assignable_permissions():
    """فهرست (کلید، برچسب) همهٔ تیک‌هایی که مدیر در فرم کاربر می‌بیند: بخش‌های CRUD + بخش‌های اختصاصی."""
    items = [(m.key, m.permission_label) for m in assignable_modules()]
    items += [(k, v) for k, v in EXTRA_PERMS.items() if k not in REGISTRY]
    return items
