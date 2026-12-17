from rest_framework.routers import DefaultRouter

from .views import BuildingViewSet, ManagerViewSet, RoomViewSet

router = DefaultRouter()
router.register("buildings", BuildingViewSet, basename="building")
router.register("rooms", RoomViewSet, basename="room")
router.register("managers", ManagerViewSet, basename="manager")

urlpatterns = router.urls
