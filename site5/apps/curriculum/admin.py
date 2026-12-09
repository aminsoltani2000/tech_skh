from django.contrib import admin

from .models import Chapter, Course, Grade, Stage, StudyField, Topic


class GradeInline(admin.TabularInline):
    model = Grade
    extra = 0


@admin.register(Stage)
class StageAdmin(admin.ModelAdmin):
    list_display = ("name", "order", "is_active")
    search_fields = ("name",)
    inlines = [GradeInline]


@admin.register(Grade)
class GradeAdmin(admin.ModelAdmin):
    list_display = ("name", "stage", "order")
    list_filter = ("stage",)
    search_fields = ("name",)


@admin.register(StudyField)
class StudyFieldAdmin(admin.ModelAdmin):
    list_display = ("name", "order", "is_active")
    search_fields = ("name",)
    filter_horizontal = ("stages",)


class ChapterInline(admin.TabularInline):
    model = Chapter
    extra = 0
    show_change_link = True


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("name", "stage", "order", "is_active")
    list_filter = ("stage", "is_active")
    search_fields = ("name",)
    inlines = [ChapterInline]


class TopicInline(admin.TabularInline):
    model = Topic
    extra = 0


@admin.register(Chapter)
class ChapterAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "grade", "order")
    list_filter = ("course__stage", "course")
    search_fields = ("title", "course__name")
    autocomplete_fields = ("course",)
    inlines = [TopicInline]


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ("title", "chapter", "order")
    search_fields = ("title", "chapter__title")
    autocomplete_fields = ("chapter",)
