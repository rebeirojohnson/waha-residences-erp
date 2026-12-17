from django.urls import path

from .views import csrf, current_user, login_view, logout_view

urlpatterns = [
    path("csrf/", csrf, name="csrf"),
    path("login/", login_view, name="login"),
    path("me/", current_user, name="current-user"),
    path("logout/", logout_view, name="logout"),
]
