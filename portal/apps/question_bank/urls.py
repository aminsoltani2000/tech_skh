from django.urls import path

from . import views

app_name = "question_bank"
urlpatterns = [
    path("", views.QuestionListView.as_view(), name="list"),
    path("questions/<int:pk>/", views.QuestionDetailView.as_view(), name="question_detail"),
    path("subjects/<slug:stage_slug>/<slug:slug>/", views.SubjectQuestionListView.as_view(), name="subject"),
]
