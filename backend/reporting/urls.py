from django.urls import path

from .views import AlertsView, BuildingsReportView, DashboardView


urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="reporting-dashboard"),
    path("buildings/", BuildingsReportView.as_view(), name="reporting-buildings"),
    path("alerts/", AlertsView.as_view(), name="reporting-alerts"),
]
