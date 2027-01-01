from unittest.mock import patch
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from matching.models import Account, Analysis
from matching.services import process_analysis
from .test_extraction import docx_bytes, pdf_bytes


@override_settings(SECURE_SSL_REDIRECT=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class APITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first = Account.objects.create_user("first@example.invalid", "Pass-Unique-Strong!5027")
        cls.second = Account.objects.create_user("second@example.invalid", "Pass-Unique-Strong!1027")

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(user=self.first)
        self.default = {"resume_text": "Private Name: Python and Docker.", "job_description": "Python and Redis"}

    def submit(self, payload=None, fmt="json"):
        with patch("matching.views.enqueue") as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse("analyses"), payload or self.default, format=fmt)
            return response, enqueue

    def test_async_job_queues_and_dispatches_id_only(self):
        response, enqueue = self.submit()
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["status"], "queued")
        self.assertIsNone(response.data["result"])
        job = Analysis.objects.get(pk=response.data["id"])
        enqueue.assert_called_once_with(job.pk)
        self.assertEqual(job.resume_skills, ["Docker", "Python"])
        self.assertEqual(job.target_skills, ["Python", "Redis"])
        self.assertNotIn("Private Name", str(job.__dict__))
        self.assertNotIn("resume_text", response.data)
        self.assertNotIn("job_description", response.data)
        process_analysis(job.pk)
        detail = self.client.get(reverse("analysis-detail", kwargs={"pk": job.pk}))
        self.assertEqual(detail.data["result"]["skill_coverage_percent"], 50)
        self.assertEqual(detail.data["result"]["missing_skills"], ["Redis"])

    def test_real_file_uploads_produce_distinct_results(self):
        for name, data, expected in [
            ("sample.pdf", pdf_bytes("Python Docker"), ["Docker", "Python"]),
            ("sample.docx", docx_bytes("Redis PostgreSQL"), ["PostgreSQL", "Redis"]),
            ("sample.txt", b"Celery", ["Celery"]),
        ]:
            response, _ = self.submit({"resume_file": SimpleUploadedFile(name, data),
                                       "job_description": "Python Docker Redis PostgreSQL Celery"}, "multipart")
            self.assertEqual(response.status_code, 202, response.data)
            job = Analysis.objects.get(pk=response.data["id"])
            self.assertEqual(job.resume_skills, expected)

    def test_missing_or_multiple_sources_rejected(self):
        for payload in ({"job_description": "Python"}, {"resume_text": "Python"}, {"resume_text": "Python", "job_description": " "}):
            response, _ = self.submit(payload)
            self.assertEqual(response.status_code, 400)
        response, _ = self.submit({"resume_text": "Python", "resume_file": SimpleUploadedFile("a.txt", b"Redis"),
                                   "job_description": "Python"}, "multipart")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Analysis.objects.exists())

    def test_bad_file_safe_error_and_no_job(self):
        response, _ = self.submit({"resume_file": SimpleUploadedFile("malicious.pdf", b"private data"),
                                   "job_description": "Python"}, "multipart")
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("private data", str(response.data))
        self.assertFalse(Analysis.objects.exists())

    def test_authenticated_owner_isolation(self):
        response, _ = self.submit()
        pk = response.data["id"]
        self.client.force_authenticate(user=self.second)
        self.assertEqual(self.client.get(reverse("analyses")).data["count"], 0)
        detail = reverse("analysis-detail", kwargs={"pk": pk})
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.assertEqual(self.client.post(reverse("analysis-retry", kwargs={"pk": pk})).status_code, 404)

    def test_owner_can_delete_and_worker_cannot_resurrect(self):
        response, _ = self.submit()
        pk = response.data["id"]
        self.assertEqual(self.client.delete(reverse("analysis-detail", kwargs={"pk": pk})).status_code, 204)
        self.assertFalse(process_analysis(pk))
        self.assertFalse(Analysis.objects.filter(pk=pk).exists())

    def test_anonymous_cannot_create_read_or_delete(self):
        response, _ = self.submit()
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(reverse("analyses")).status_code, 401)
        self.assertEqual(self.client.post(reverse("analyses"), self.default, format="json").status_code, 401)
        self.assertEqual(self.client.delete(reverse("analysis-detail", kwargs={"pk": response.data["id"]})).status_code, 401)

    def test_unknown_target_returns_null_not_a_default_score(self):
        response, _ = self.submit({"resume_text": "Python", "job_description": "Creative ideation"})
        process_analysis(response.data["id"])
        job = Analysis.objects.get(pk=response.data["id"])
        self.assertIsNone(job.result["skill_coverage_percent"])
        self.assertEqual(job.result["status"], "no_recognized_target_skills")

    def test_retry_only_failed(self):
        response, _ = self.submit()
        pk = response.data["id"]
        retry = reverse("analysis-retry", kwargs={"pk": pk})
        self.assertEqual(self.client.post(retry).status_code, 409)
        Analysis.objects.filter(pk=pk).update(status="failed", attempt=3, error_code="attempt_limit")
        with patch("matching.views.enqueue") as send:
            with self.captureOnCommitCallbacks(execute=True):
                result = self.client.post(retry)
            self.assertEqual(result.status_code, 202)
            send.assert_called_once()
        job = Analysis.objects.get(pk=pk)
        self.assertEqual(job.attempt, 0)
        self.assertEqual(job.status, "queued")
        self.assertEqual(job.error_code, "")

    def test_large_request_rejected(self):
        response, _ = self.submit({"resume_file": SimpleUploadedFile("big.txt", b"x" * (3 * 1024 * 1024)),
                                   "job_description": "Python"}, "multipart")
        self.assertEqual(response.status_code, 413)

    def test_registration_validation_and_case_insensitive_duplicate(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.post(reverse("register"), {"email": "new@example.invalid", "password": "123456789012"}).status_code, 400)
        result = self.client.post(reverse("register"), {"email": "NEW@example.invalid", "password": "Unique-Pass!Azure89110"})
        self.assertEqual(result.status_code, 201)
        self.assertNotIn("password", result.data)
        self.assertEqual(result.data["email"], "new@example.invalid")
        duplicate = self.client.post(reverse("register"), {"email": "NEW@example.invalid", "password": "Unique-Pass!Azure89110"})
        self.assertEqual(duplicate.status_code, 400)

    def test_auth_jwt_rotation_logout_and_private_me(self):
        self.client.force_authenticate(user=None)
        login = self.client.post(reverse("token"), {"email": "FIRST@EXAMPLE.INVALID", "password": "Pass-Unique-Strong!5027"})
        self.assertEqual(login.status_code, 200, login.data)
        access, refresh = login.data["access"], login.data["refresh"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assertEqual(self.client.get(reverse("me")).data["email"], self.first.email)
        rotated = self.client.post(reverse("token-refresh"), {"refresh": refresh})
        self.assertEqual(rotated.status_code, 200)
        self.assertEqual(self.client.post(reverse("token-refresh"), {"refresh": refresh}).status_code, 401)
        self.assertEqual(self.client.post(reverse("logout"), {"refresh": rotated.data["refresh"]}).status_code, 200)
        self.assertEqual(self.client.post(reverse("token-refresh"), {"refresh": rotated.data["refresh"]}).status_code, 401)

    def test_cannot_logout_another_account(self):
        refresh = str(RefreshToken.for_user(self.second))
        self.assertEqual(self.client.post(reverse("logout"), {"refresh": refresh}).status_code, 403)

    def test_auth_rate_limit(self):
        self.client.force_authenticate(user=None)
        for _ in range(10):
            result = self.client.post(reverse("token"), {"email": "missing@example.invalid", "password": "bad"})
            self.assertIn(result.status_code, (400, 401))
        self.assertEqual(self.client.post(reverse("token"), {"email": "missing@example.invalid", "password": "bad"}).status_code, 429)
