from django.conf import settings
from django.contrib import admin
from django.urls import path

from . import login, views

urlpatterns = [
    path("", views.report, name="report"),
    path("precios/<str:ticker>", views.prices, name="prices"),
    path("avatar/<int:user_id>", views.avatar, name="avatar"),
    path("admin/", admin.site.urls),
]
if settings.SUPABASE_URL:
    urlpatterns += [
        path("login", login.page, name="login"),
        path("login/google", login.start, name="login-google"),
        path("login/callback", login.callback, name="login-callback"),
    ]
