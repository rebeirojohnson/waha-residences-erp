from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import (
    DepositTransactionViewSet,
    ExpenseCategoryViewSet,
    ExpenseViewSet,
    FinancialSummaryView,
    OutstandingView,
    PaymentViewSet,
    RentChargeViewSet,
)

router = DefaultRouter()
router.register("rent-charges", RentChargeViewSet, basename="rent-charge")
router.register("payments", PaymentViewSet, basename="payment")
router.register(
    "deposit-transactions",
    DepositTransactionViewSet,
    basename="deposit-transaction",
)
router.register("expense-categories", ExpenseCategoryViewSet, basename="expense-category")
router.register("expenses", ExpenseViewSet, basename="expense")

urlpatterns = [
    path("finance/summary/", FinancialSummaryView.as_view(), name="finance-summary"),
    path("finance/outstanding/", OutstandingView.as_view(), name="finance-outstanding"),
] + router.urls
