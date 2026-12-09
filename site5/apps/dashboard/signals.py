from apps.core import permissions as perms

from . import activity


def on_login(sender, request, user, **kwargs):
    if perms.has_dashboard_access(user):
        activity.log(user, activity.A.LOGIN, label=user.get_full_name() or user.username)


def on_login_failed(sender, credentials, request=None, **kwargs):
    name = str((credentials or {}).get("username", ""))[:150]
    activity.log(None, activity.A.LOGIN_FAILED, label=name, detail="نام کاربری یا گذرواژهٔ نادرست")


def on_logout(sender, request, user, **kwargs):
    if user is not None and perms.has_dashboard_access(user):
        activity.log(user, activity.A.LOGOUT, label=user.get_full_name() or user.username)
