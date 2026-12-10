from django.urls import path

from . import views

app_name = "certificates"

urlpatterns = [
    path("verify/<str:token>/", views.verify, name="verify"),
    path("get/<str:slug>/", views.receipt, name="receipt"),
    path("get/<str:slug>/my/", views.receipt_result, name="receipt_result"),
    path("get/<str:slug>/image/", views.receipt_image, name="receipt_image"),
    path("get/<str:slug>/download/<str:fmt>/", views.receipt_download, name="receipt_download"),
]
