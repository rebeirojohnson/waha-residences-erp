import json

from django.test import Client, TestCase

from .models import AuditLog, User


class AuthenticationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="owner",
            email="owner@example.test",
            phone_number="+971500000001",
            role=User.Role.OWNER,
            password="test-password",
        )
        self.client = Client(enforce_csrf_checks=True)

    def test_csrf_bootstrap_sets_cookie_and_returns_token(self):
        response = self.client.get("/api/auth/csrf/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("csrfToken", response.json())
        self.assertIn("csrftoken", response.cookies)

    def test_login_requires_csrf(self):
        response = self.client.post(
            "/api/auth/login/",
            data=json.dumps({"username": "owner", "password": "test-password"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)

    def test_login_creates_session_and_audit_event(self):
        token = self.client.get("/api/auth/csrf/").json()["csrfToken"]
        response = self.client.post(
            "/api/auth/login/",
            data=json.dumps({"username": "owner", "password": "test-password"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user"]["role"], User.Role.OWNER)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
        self.assertTrue(
            AuditLog.objects.filter(
                actor=self.user,
                action=AuditLog.Action.LOGIN,
                record_id=self.user.id,
            ).exists()
        )

    def test_soft_deleted_user_cannot_authenticate(self):
        self.user.soft_delete(actor=self.user)
        token = self.client.get("/api/auth/csrf/").json()["csrfToken"]
        response = self.client.post(
            "/api/auth/login/",
            data=json.dumps({"username": "owner", "password": "test-password"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(response.status_code, 401)
