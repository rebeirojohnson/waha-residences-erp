from rest_framework.routers import DefaultRouter

from .views import AgreementViewSet, TenantAssignmentViewSet, TenantViewSet

router = DefaultRouter()
router.register("tenants", TenantViewSet, basename="tenant")
router.register(
    "tenant-assignments",
    TenantAssignmentViewSet,
    basename="tenant-assignment",
)
router.register("agreements", AgreementViewSet, basename="agreement")

urlpatterns = router.urls
