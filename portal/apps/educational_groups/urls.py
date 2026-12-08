from django.urls import path

from . import views

app_name = "educational_groups"
urlpatterns = [
    path("", views.GroupListView.as_view(), name="list"),
    path("level/<slug:slug>/", views.StageGroupListView.as_view(), name="level"),
    path("<slug:slug>/", views.GroupDetailView.as_view(), name="detail"),
]
