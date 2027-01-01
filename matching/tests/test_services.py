from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone

from matching.models import Account, Analysis
from matching.services import claim_analysis, complete_analysis, process_analysis, recoverable_ids, retry_analysis
from matching.skills import score_skills
from matching.tasks import enqueue
from kombu.exceptions import OperationalError as BrokerError


def fixture():
    owner = Account.objects.create_user("owner@example.invalid")
    return Analysis.objects.create(owner=owner, resume_skills=["Python"], target_skills=["Python", "Docker"])


class ServiceTests(TestCase):
    def setUp(self):
        self.job = fixture()

    def test_duplicate_delivery_is_idempotent(self):
        self.assertTrue(process_analysis(self.job.pk))
        self.assertFalse(process_analysis(self.job.pk))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, "completed")
        self.assertEqual(self.job.attempt, 1)

    def test_stale_worker_cannot_overwrite_new_lease(self):
        old, *_ = claim_analysis(self.job.pk)
        self.assertIsNone(claim_analysis(self.job.pk))
        Analysis.objects.filter(pk=self.job.pk).update(lease_expires_at=timezone.now()-timedelta(seconds=1))
        new, *_ = claim_analysis(self.job.pk)
        self.assertNotEqual(old, new)
        self.assertFalse(complete_analysis(self.job.pk, old, {"wrong": True}))
        self.assertTrue(complete_analysis(self.job.pk, new, score_skills(["Python"], ["Python"])))
        self.job.refresh_from_db()
        self.assertEqual(self.job.result["skill_coverage_percent"], 100)

    def test_attempt_limit_and_retry(self):
        for _ in range(3):
            self.assertIsNotNone(claim_analysis(self.job.pk))
            Analysis.objects.filter(pk=self.job.pk).update(lease_expires_at=timezone.now()-timedelta(seconds=1))
        self.assertIsNone(claim_analysis(self.job.pk))
        self.job.refresh_from_db()
        self.assertEqual(self.job.error_code, "attempt_limit")
        self.assertTrue(retry_analysis(self.job.pk, self.job.owner_id))
        self.assertTrue(process_analysis(self.job.pk))

    def test_exception_never_stores_internal_message(self):
        with patch("matching.services.score_skills", side_effect=RuntimeError("private text")):
            self.assertTrue(process_analysis(self.job.pk))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, "failed")
        self.assertEqual(self.job.error_code, "analysis_failed")
        self.assertNotIn("private text", str(self.job.__dict__))

    def test_recovery_finds_queued_and_expired_not_active(self):
        self.assertIn(self.job.pk, recoverable_ids())
        claim_analysis(self.job.pk)
        self.assertNotIn(self.job.pk, recoverable_ids())
        Analysis.objects.filter(pk=self.job.pk).update(lease_expires_at=timezone.now()-timedelta(seconds=1))
        self.assertIn(self.job.pk, recoverable_ids())

    def test_broker_failure_keeps_queued_job(self):
        with patch("matching.tasks.analyze.delay", side_effect=BrokerError("offline")):
            enqueue(self.job.pk)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, "queued")
        self.assertIn(self.job.pk, recoverable_ids())

    def test_database_rejects_processing_without_lease(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Analysis.objects.filter(pk=self.job.pk).update(status="processing")

    def test_expired_lease_cannot_finish_even_before_reclaim(self):
        token, *_ = claim_analysis(self.job.pk)
        Analysis.objects.filter(pk=self.job.pk).update(lease_expires_at=timezone.now()-timedelta(seconds=1))
        self.assertFalse(complete_analysis(self.job.pk, token, {"wrong": True}))


@skipUnlessDBFeature("has_select_for_update")
class PostgreSQLConcurrencyTests(TransactionTestCase):
    def test_only_one_simultaneous_worker_claims_job(self):
        job = fixture()
        sync = Barrier(2)

        def claim():
            close_old_connections()
            try:
                sync.wait(timeout=10)
                return claim_analysis(job.pk)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(claim), pool.submit(claim)]
            claims = [future.result(timeout=20) for future in futures]
        self.assertEqual(sum(item is not None for item in claims), 1)
        job.refresh_from_db()
        self.assertEqual(job.attempt, 1)

    def test_duplicate_processing_has_only_one_completion(self):
        job = fixture()
        sync = Barrier(2)

        def work():
            close_old_connections()
            try:
                sync.wait(timeout=10)
                return process_analysis(job.pk)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(work), pool.submit(work)]
            self.assertEqual(sorted(f.result(timeout=20) for f in futures), [False, True])
        job.refresh_from_db()
        self.assertEqual(job.attempt, 1)
        self.assertEqual(job.status, "completed")
