"""Behaviour that only a real PostgreSQL server shows."""
import threading

import pytest
from django.db import connection

from apps.labs import services
from apps.labs.models import LabEnvironment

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
