from django.urls import path

from . import captcha, views

app_name = "certificates"

urlpatterns = [
    # «گواهی‌های من»: صفحهٔ سراسری (دکمهٔ صفحهٔ اصلی)
    path("my/", views.my, name="my"),
    path("my/list/", views.my_list, name="my_list"),
    path("my/zip/<str:fmt>/", views.my_zip, name="my_zip"),
    path("my/view/<str:vid>/", views.my_detail, name="my_detail"),
    path("my/thumb/<str:vid>/", views.my_image, {"size": "thumb"}, name="my_thumb"),
    path("my/image/<str:vid>/", views.my_image, {"size": "full"}, name="my_image"),
    path("my/download/<str:vid>/<str:fmt>/", views.my_download, name="my_download"),
    path("captcha/", captcha.image_view, name="captcha"),
    path("verify/<str:token>/", views.verify, name="verify"),
    path("get/<str:slug>/", views.receipt, name="receipt"),
    path("get/<str:slug>/my/", views.receipt_result, name="receipt_result"),
    path("get/<str:slug>/image/", views.receipt_image, name="receipt_image"),
    path("get/<str:slug>/download/<str:fmt>/", views.receipt_download, name="receipt_download"),
]
