from decimal import Decimal

from rest_framework import serializers

from .models import DepositTransaction, Expense, ExpenseCategory, Payment, RentCharge


class RentChargeSerializer(serializers.ModelSerializer):
    agreement_reference = serializers.CharField(
        source="agreement.agreement_reference", read_only=True
    )
    building_id = serializers.IntegerField(
        source="agreement.room.building_id", read_only=True
    )
    room_number = serializers.CharField(source="agreement.room.number", read_only=True)
    paid_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    remaining_amount = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()

    class Meta:
        model = RentCharge
        fields = (
            "id",
            "charge_reference",
            "agreement",
            "agreement_reference",
            "building_id",
            "room_number",
            "due_date",
            "amount",
            "paid_amount",
            "remaining_amount",
            "payment_status",
            "cancelled_at",
            "cancellation_reason",
            "created_at",
        )

    def get_remaining_amount(self, obj):
        return f"{obj.amount - obj.paid_amount:.2f}"

    def get_payment_status(self, obj):
        if obj.cancelled_at:
            return "cancelled"
        if obj.paid_amount == 0:
            return "unpaid"
        if obj.paid_amount < obj.amount:
            return "partially_paid"
        return "paid"


class PaymentSerializer(serializers.ModelSerializer):
    charge_reference = serializers.CharField(source="rent_charge.charge_reference", read_only=True)

    class Meta:
        model = Payment
        fields = (
            "id",
            "payment_reference",
            "rent_charge",
            "charge_reference",
            "payment_date",
            "amount",
            "payment_method",
            "request_key",
            "received_by_manager",
            "notes",
            "created_at",
        )


class PaymentCreateSerializer(serializers.Serializer):
    payment_date = serializers.DateField()
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    payment_method = serializers.ChoiceField(choices=Payment.Method.choices)
    request_key = serializers.UUIDField()
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True)


class DepositTransactionSerializer(serializers.ModelSerializer):
    agreement_reference = serializers.CharField(
        source="agreement.agreement_reference", read_only=True
    )

    class Meta:
        model = DepositTransaction
        fields = (
            "id",
            "transaction_reference",
            "agreement",
            "agreement_reference",
            "transaction_type",
            "transaction_date",
            "amount",
            "payment_method",
            "request_key",
            "processed_by_manager",
            "notes",
            "created_at",
        )


class DepositTransactionCreateSerializer(serializers.Serializer):
    transaction_type = serializers.ChoiceField(choices=DepositTransaction.Type.choices)
    transaction_date = serializers.DateField()
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    payment_method = serializers.ChoiceField(
        choices=Payment.Method.choices,
        required=False,
        allow_null=True,
    )
    request_key = serializers.UUIDField()
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs["transaction_type"] == DepositTransaction.Type.WITHHELD:
            if attrs.get("payment_method") is not None:
                raise serializers.ValidationError(
                    {"payment_method": "Withholding cannot have a payment method."}
                )
        elif not attrs.get("payment_method"):
            raise serializers.ValidationError(
                {"payment_method": "Collection and refund require a payment method."}
            )
        return attrs


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ("id", "code", "name", "description", "is_active")


class ExpenseSerializer(serializers.ModelSerializer):
    category_code = serializers.CharField(source="category.code", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    building_code = serializers.CharField(source="building.code", read_only=True)

    class Meta:
        model = Expense
        fields = (
            "id",
            "expense_reference",
            "building",
            "building_code",
            "category",
            "category_code",
            "category_name",
            "expense_date",
            "amount",
            "description",
            "recorded_by_manager",
            "maintenance_request",
            "created_at",
        )


class ExpenseCreateSerializer(serializers.Serializer):
    building_id = serializers.IntegerField(min_value=1)
    category_id = serializers.IntegerField(min_value=1)
    expense_date = serializers.DateField()
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    description = serializers.CharField(max_length=500)
