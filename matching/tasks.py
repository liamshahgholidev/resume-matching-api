import logging
from celery import shared_task
from django.core.management import call_command
from django.db import OperationalError
from kombu.exceptions import OperationalError as BrokerError

from .services import process_analysis, recoverable_ids

logger = logging.getLogger(__name__)


@shared_task(name="matching.tasks.analyze", autoretry_for=(OperationalError,), retry_backoff=True,
             retry_jitter=True, max_retries=3)
def analyze(analysis_id):
    return process_analysis(analysis_id)


def enqueue(analysis_id):
    try:
        analyze.delay(str(analysis_id))
    except (BrokerError, OSError):
        # Queued state survives broker failure and the periodic recovery task can dispatch it.
        logger.warning("Matching dispatch unavailable; retained queued job.")


@shared_task(name="matching.tasks.recover_jobs", autoretry_for=(OperationalError,), retry_backoff=True, max_retries=3)
def recover_jobs():
    ids = recoverable_ids()
    for analysis_id in ids:
        enqueue(analysis_id)
    return len(ids)


@shared_task(name="matching.tasks.purge_expired_tokens")
def purge_expired_tokens():
    call_command("flushexpiredtokens")
