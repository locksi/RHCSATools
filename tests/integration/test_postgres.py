"""Behaviour that only a real PostgreSQL server shows."""
import threading

import pytest
from django.db import connection

from apps.labs import jobs, services
from apps.labs.models import LabEnvironment, LabJob

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(connection.vendor != "postgresql", reason="needs PostgreSQL"),
]


def race(*calls):
    barrier, outcomes = threading.Barrier(len(calls)), []

    def run(call):
        barrier.wait()
        try:
            call()
            outcomes.append("ok")
        except services.LabError:
            outcomes.append("refused")
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    return sorted(outcomes)


def test_concurrent_creation_yields_one_lab(django_user_model):
    user = django_user_model.objects.create_user("racer")
    assert race(*[lambda: services.create_lab(user, "single")] * 2) == ["ok", "refused"]
    assert LabEnvironment.objects.count() == 1


def test_concurrent_starts_are_serialised(django_user_model):
    user = django_user_model.objects.create_user("racer")
    lab = services.create_lab(user, "single")
    assert race(*[lambda: services.perform(user, lab.id, "start")] * 2) == ["ok", "refused"]


def test_concurrent_requests_queue_one_job(django_user_model, settings):
    user = django_user_model.objects.create_user("racer")
    lab = services.create_lab(user, "single")
    settings.RHCSA_JOBS_INLINE = False  # the job stays queued, so the second request must see it
    assert race(*[lambda: services.perform(user, lab.id, "start")] * 2) == ["ok", "refused"]
    assert LabJob.objects.filter(status=LabJob.Status.QUEUED).count() == 1


def test_concurrent_workers_never_share_a_job(django_user_model, settings):
    settings.RHCSA_JOBS_INLINE = False
    services.create_lab(django_user_model.objects.create_user("one"), "single")
    services.create_lab(django_user_model.objects.create_user("two"), "single")
    claimed = []

    def take(name):
        job = jobs.claim(name)
        if job:
            claimed.append(job.pk)

    race(*[lambda name=name: take(name) for name in ("a", "b", "c", "d")])
    assert len(claimed) == len(set(claimed)) == 2
