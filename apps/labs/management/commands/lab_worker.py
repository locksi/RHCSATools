"""The background worker: runs lab jobs, recovers from crashes and tidies up."""
import logging
import os
import signal
import socket
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.exercises import exams
from apps.labs import jobs, services

logger = logging.getLogger("apps.labs.worker")
SWEEP_SECONDS = 60


def sweep():
    jobs.recover_stale()
    services.cleanup_expired()
    services.stop_idle()
    exams.expire_all()
    try:
        services.remove_orphans()
    except services.LabError as exc:
        logger.warning("%s", exc)


class Command(BaseCommand):
    help = "Run background lab jobs."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="run what is queued, then exit")

    def handle(self, *args, once=False, **options):
        name = f"{socket.gethostname()}:{os.getpid()}"
        stopping = []
        if not once:
            signal.signal(signal.SIGTERM, lambda *_: stopping.append(True))
            signal.signal(signal.SIGINT, lambda *_: stopping.append(True))
        swept = 0.0
        while not stopping:
            if not once:
                close_old_connections()
            try:
                if time.monotonic() - swept > SWEEP_SECONDS or once:
                    sweep()
                    swept = time.monotonic()
                job = jobs.claim(name)
                if job:
                    jobs.execute(job)
                    continue
            except Exception:
                if once:
                    raise
                logger.exception("Worker loop error; retrying")
                time.sleep(5)
            if once:
                return
            time.sleep(settings.RHCSA_WORKER_POLL_SECONDS)
