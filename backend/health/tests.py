from unittest.mock import patch

from django.test import SimpleTestCase


class HealthEndpointTests(SimpleTestCase):
    databases = {"default"}

    @patch("health.views.connection.cursor")
    def test_reports_connected_database(self, cursor):
        response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(response.content, {"status": "ok", "database": "connected"})
        cursor.return_value.__enter__.return_value.execute.assert_called_once_with("SELECT 1")

    @patch("health.views.connection.cursor", side_effect=RuntimeError("database down"))
    def test_reports_unavailable_database(self, cursor):
        response = self.client.get("/api/health/")

        self.assertEqual(response.status_code, 503)
        self.assertJSONEqual(
            response.content,
            {"status": "unhealthy", "database": "unavailable"},
        )
