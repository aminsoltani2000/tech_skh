class UnicodeSlugConverter:
    """مبدل مسیر برای اسلاگ یونیکد (فارسی). مبدل پیش‌فرض `slug` جنگو فقط ASCII می‌پذیرد."""

    regex = r"[-\w]+"

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value
