from django.urls import path

from . import views

app_name = "organizations"
urlpatterns = [
    path("", views.OrganizationIndexView.as_view(), name="index"),
    path("secretariats/", views.SecretariatListView.as_view(), name="secretariat_list"),
    path("secretariats/<slug:slug>/", views.SecretariatDetailView.as_view(), name="secretariat_detail"),
    path("quality-groups/", views.QualityGroupListView.as_view(), name="quality_group_list"),
    path("quality-groups/<slug:slug>/", views.QualityGroupDetailView.as_view(), name="quality_group_detail"),
]
