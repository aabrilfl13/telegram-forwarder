from django.contrib import admin
from django.urls import path

from . import views

urlpatterns = [
    path("", views.report, name="report"),
    path("precios/<str:ticker>", views.prices, name="prices"),
    path("avatar/<int:user_id>", views.avatar, name="avatar"),
    path("admin/", admin.site.urls),
]
