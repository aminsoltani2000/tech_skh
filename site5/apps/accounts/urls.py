from django.contrib.auth.views import LogoutView
from django.urls import path

from apps.sms import views as sms_views

from . import views

app_name = "accounts"
urlpatterns = [
    path("login/", views.SiteLoginView.as_view(), name="login"),
    path("login/sms/", sms_views.SmsLoginRequestView.as_view(), name="sms_login"),
    path("login/sms/verify/", sms_views.SmsLoginVerifyView.as_view(), name="sms_verify"),
    path("login/sms/resend/", sms_views.SmsLoginResendView.as_view(), name="sms_resend"),
    path("logout/", LogoutView.as_view(), name="logout"),  # فقط POST (Django 5)
    path("register/", views.RegisterView.as_view(), name="register"),
    # لینک دعوت/بازنشانی گذرواژه (مدیر می‌سازد: داشبورد ← کاربران)
    path("reset/done/", views.SitePasswordSetDoneView.as_view(), name="password_reset_complete"),
    path("reset/<uidb64>/<token>/", views.SitePasswordSetView.as_view(), name="password_reset_confirm"),
]
