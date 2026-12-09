from django.contrib import admin

from .models import Person


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("full_name", "title", "workplace", "is_active")
    list_filter = ("is_active",)
    search_fields = ("first_name", "last_name", "title", "workplace")
    autocomplete_fields = ("user",)
