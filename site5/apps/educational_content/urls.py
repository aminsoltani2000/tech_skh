from django.urls import path

from . import views

app_name = "educational_content"
urlpatterns = [
    path("", views.ContentListView.as_view(), name="list"),
    path("subjects/<slug:stage_slug>/<slug:slug>/", views.SubjectContentListView.as_view(), name="subject"),
    path("grades/<slug:stage_slug>/<slug:slug>/", views.GradeContentListView.as_view(), name="grade"),
    path("<slug:slug>/", views.ContentDetailView.as_view(), name="detail"),
]
