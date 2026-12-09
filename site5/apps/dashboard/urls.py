from django.urls import path, re_path

from apps.curriculum import dashboard_views as cv

from apps.sms import dashboard_views as sms_dv

from . import basedata as bd
from . import views, views_extra
from .registry import REGISTRY

app_name = "dashboard"

urlpatterns = [
    path("", views.DashboardHomeView.as_view(), name="home"),
    path("analytics/", views.AnalyticsView.as_view(), name="analytics"),
    path("system/", views.SystemView.as_view(), name="system"),
    path("system/stats.json", views.SystemStatsJsonView.as_view(), name="system_stats"),
    path("users/", views.UserListView.as_view(), name="users_list"),
    path("users/create/", views.UserFormView.as_view(), name="users_create"),
    path("users/<int:pk>/edit/", views.UserFormView.as_view(), name="users_edit"),
    path("users/<int:pk>/delete/", views.UserDeleteView.as_view(), name="users_delete"),
    path("users/<int:pk>/link/", views.UserLinkView.as_view(), name="users_link"),
    path("users/bulk/", views.UserBulkView.as_view(), name="users_bulk"),
    path("sms/", sms_dv.SmsSettingsView.as_view(), name="sms_settings"),
    path("password/", views.PasswordChangeView.as_view(), name="password"),
    path("contact-messages/", views.ContactListView.as_view(), name="contact_list"),
    path("contact-messages/<int:pk>/", views.ContactDetailView.as_view(), name="contact_detail"),
    path("trash/", views_extra.TrashView.as_view(), name="trash"),
    path("activity/", views_extra.ActivityView.as_view(), name="activity"),
    path("editor/upload-image/", views_extra.EditorImageUploadView.as_view(), name="editor_upload"),
    # تنظیمات سایت (فقط مدیر): بنر، افراد، دسته‌ها، برچسب‌ها، سال تحصیلی، سامانه‌های مرتبط، منوها
    path("data/", bd.BaseDataHomeView.as_view(), name="data_home"),
    path("data/menus/<int:pk>/stage-submenu/", bd.MenuStageSubmenuView.as_view(), name="data_menu_stages"),
    path("data/<slug:entity>/", bd.BaseDataListView.as_view(), name="data_list"),
    path("data/<slug:entity>/create/", bd.BaseDataFormView.as_view(), name="data_create"),
    path("data/<slug:entity>/<int:pk>/edit/", bd.BaseDataFormView.as_view(), name="data_edit"),
    path("data/<slug:entity>/<int:pk>/delete/", bd.BaseDataDeleteView.as_view(), name="data_delete"),
    # ساختار آموزشی (فقط مدیر): مقطع، پایه، رشته، درس، فصل، مبحث
    path("curriculum/", cv.CurriculumHomeView.as_view(), name="curriculum_home"),
    path("curriculum/<slug:entity>/", cv.CurriculumListView.as_view(), name="curriculum_list"),
    path("curriculum/<slug:entity>/create/", cv.CurriculumFormView.as_view(), name="curriculum_create"),
    path("curriculum/<slug:entity>/<int:pk>/edit/", cv.CurriculumFormView.as_view(), name="curriculum_edit"),
    path("curriculum/<slug:entity>/<int:pk>/delete/", cv.CurriculumDeleteView.as_view(), name="curriculum_delete"),
]

for key, module in REGISTRY.items():
    n = module.url_name
    urlpatterns += [
        path(f"{key}/", views.ModuleListView.as_view(module=module), name=f"{n}_list"),
        path(f"{key}/create/", views.ModuleCreateView.as_view(module=module), name=f"{n}_create"),
        path(f"{key}/bulk/", views.ModuleBulkView.as_view(module=module), name=f"{n}_bulk"),
        path(f"{key}/<int:pk>/edit/", views.ModuleUpdateView.as_view(module=module), name=f"{n}_edit"),
        path(f"{key}/<int:pk>/delete/", views.ModuleDeleteView.as_view(module=module), name=f"{n}_delete"),
        path(f"{key}/<int:pk>/preview/", views.ModulePreviewView.as_view(module=module), name=f"{n}_preview"),
        re_path(
            rf"^{key}/(?P<pk>\d+)/(?P<action>publish|archive|draft)/$",
            views.ModuleActionView.as_view(module=module), name=f"{n}_action",
        ),
    ]
