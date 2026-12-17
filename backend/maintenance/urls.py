from rest_framework.routers import DefaultRouter

from .views import MaintenanceRequestViewSet

router = DefaultRouter()
router.register("maintenance-requests", MaintenanceRequestViewSet, basename="maintenance-request")

urlpatterns = router.urls
