from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from accounts.models import User
from finance.models import ExpenseCategory
from properties.models import Building, Room


class DemoSeedTests(TestCase):
    @patch.dict(
        "os.environ",
        {
            "DEMO_OWNER_PASSWORD": "owner-demo-password",
            "DEMO_MANAGER_PASSWORD": "manager-demo-password",
        },
    )
    def test_seed_is_repeatable(self):
        output = StringIO()

        call_command("seed_demo", "--confirm", stdout=output)
        first_counts = (
            User.all_objects.filter(username__endswith="@waha.demo").count(),
            Building.all_objects.filter(code__startswith="WAHA-").count(),
            Room.all_objects.filter(building__code__startswith="WAHA-").count(),
            ExpenseCategory.all_objects.count(),
        )
        call_command("seed_demo", "--confirm", stdout=output)

        self.assertEqual(
            first_counts,
            (
                User.all_objects.filter(username__endswith="@waha.demo").count(),
                Building.all_objects.filter(code__startswith="WAHA-").count(),
                Room.all_objects.filter(building__code__startswith="WAHA-").count(),
                ExpenseCategory.all_objects.count(),
            ),
        )
        self.assertEqual(first_counts, (4, 4, 13, 6))
