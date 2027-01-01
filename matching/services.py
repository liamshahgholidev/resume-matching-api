"""Database-owned job claims with short leases and fenced completion."""
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Analysis
from .skills import score_skills

MAX_ATTEMPTS = 3
LEASE_SECONDS = 90


@transaction.atomic
def claim_analysis(analysis_id):
    job = Analysis.objects.select_for_update().filter(pk=analysis_id).first()
    if job is None or job.status in {Analysis.Status.COMPLETED, Analysis.Status.FAILED}:
        return None
    now = timezone.now()
    if job.status == Analysis.Status.PROCESSING and job.lease_expires_at > now:
        return None
    if job.attempt >= MAX_ATTEMPTS:
        job.status = Analysis.Status.FAILED
        job.error_code = "attempt_limit"
        job.lease_token = None
        job.lease_expires_at = None
        job.save(update_fields=["status", "error_code", "lease_token", "lease_expires_at", "updated_at"])
        return None
    job.attempt += 1
    job.status = Analysis.Status.PROCESSING
    job.error_code = ""
    job.lease_token = uuid.uuid4()
    job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
    job.save(update_fields=["status", "attempt", "error_code", "lease_token", "lease_expires_at", "updated_at"])
    return job.lease_token, job.resume_skills, job.target_skills


def complete_analysis(analysis_id, token, result=None, error_code=""):
    # Fencing prevents a timed-out worker from overwriting a newer result.
    return bool(Analysis.objects.filter(pk=analysis_id, status=Analysis.Status.PROCESSING,
           lease_token=token, lease_expires_at__gt=timezone.now()).update(
        status=Analysis.Status.FAILED if error_code else Analysis.Status.COMPLETED,
        result=result or {}, error_code=error_code, lease_token=None,
        lease_expires_at=None, updated_at=timezone.now()))


def process_analysis(analysis_id):
    claim = claim_analysis(analysis_id)
    if claim is None:
        return False
    token, resume, target = claim
    try:
        result = score_skills(resume, target)
    except Exception:
        return complete_analysis(analysis_id, token, error_code="analysis_failed")
    return complete_analysis(analysis_id, token, result=result)


@transaction.atomic
def retry_analysis(analysis_id, owner_id):
    job = Analysis.objects.select_for_update().filter(pk=analysis_id, owner_id=owner_id).first()
    if job is None:
        return None
    if job.status != Analysis.Status.FAILED:
        return False
    job.status = Analysis.Status.QUEUED
    job.result = {}
    job.error_code = ""
    job.attempt = 0
    job.save(update_fields=["status", "result", "error_code", "attempt", "updated_at"])
    return True


def recoverable_ids(limit=100):
    return list(Analysis.objects.filter(Q(status=Analysis.Status.QUEUED)
                | Q(status=Analysis.Status.PROCESSING, lease_expires_at__lte=timezone.now()))
                .order_by("created_at", "id").values_list("pk", flat=True)[:limit])
