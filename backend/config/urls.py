from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("properties.urls")),
    path("api/", include("rentals.urls")),
    path("api/", include("finance.urls")),
    path("api/", include("maintenance.urls")),
    path("api/reporting/", include("reporting.urls")),
    path("api/", include("health.urls")),
]
