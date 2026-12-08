from django import forms


class SharedChoicesMixin:
    """
    فرم‌های یک FormSet هر کدام Queryset گزینه‌ها را جداگانه اجرا می‌کنند (N Query برای N فرم).
    این Mixin گزینه‌ها را یک‌بار می‌خواند و بین همهٔ فرم‌ها به اشتراک می‌گذارد.
    """

    def add_fields(self, form, index):
        super().add_fields(form, index)
        cache = self.__dict__.setdefault("_choice_cache", {})
        for name, fld in form.fields.items():
            if (isinstance(fld, forms.ModelChoiceField) and not isinstance(fld, forms.models.InlineForeignKeyField)
                    and not fld.widget.is_hidden):  # فیلد hidden (id) گزینه‌ای رندر نمی‌کند؛ ارزیابی‌اش N+1 می‌سازد
                if name not in cache:
                    cache[name] = list(fld.choices)
                fld.choices = cache[name]


def shared(formset_class):
    return type(formset_class.__name__, (SharedChoicesMixin, formset_class), {})
