import os
import time
from unittest import skipUnless

from celery.contrib.testing.worker import start_worker
from django.db import close_old_connections
from django.test import TransactionTestCase, skipUnlessDBFeature

from config.celery import app
from matching.models import Analysis
from matching.tasks import analyze, recover_jobs
from .test_services import fixture


@skipUnless(os.environ.get("RUN_BROKER_TESTS") == "1", "requires Redis broker")
@skipUnlessDBFeature("has_select_for_update")
class BrokerIntegrationTests(TransactionTestCase):
    def test_recovery_dispatches_queued_job_to_real_worker(self):
        job = fixture()
        with start_worker(app, perform_ping_check=False, pool="solo", loglevel="WARNING", shutdown_timeout=15):
            recover_jobs.delay()
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                close_old_connections()
                if Analysis.objects.get(pk=job.pk).status == "completed":
                    break
                time.sleep(0.1)
        job.refresh_from_db()
        self.assertEqual(job.status, "completed")
        self.assertEqual(job.result["skill_coverage_percent"], 50)
