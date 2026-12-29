import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.labs import services
from apps.labs.models import EnvironmentType, LabEnvironment, LabSnapshot
from apps.labs.providers.base import ProviderError
from apps.labs.providers.development import DevelopmentProvider

pytestmark = pytest.mark.django_db
Status = LabEnvironment.Status


def test_create_records_a_simulated_environment(user):
    lab = services.create_lab(user, "storage")
    assert lab.environment_type == EnvironmentType.SIMULATED and lab.status == Status.STOPPED
    assert lab.machines.get().disks == [{"name": "disk1", "size_gib": 10}, {"name": "disk2", "size_gib": 5}]


def test_one_live_lab_at_a_time(user):
    services.create_lab(user, "single")
    with pytest.raises(services.LabError, match="End the current lab"):
        services.create_lab(user, "single")


def test_lifecycle_and_checkpoint(user):
    lab = services.create_lab(user, "storage")
    for action, status in [("checkpoint", Status.STOPPED), ("start", Status.RUNNING),
                           ("pause", Status.PAUSED), ("resume", Status.RUNNING),
                           ("restart", Status.RUNNING), ("stop", Status.STOPPED),
                           ("restore", Status.STOPPED), ("reset", Status.STOPPED),
                           ("destroy", Status.DESTROYED)]:
        assert services.perform(user, lab.id, action).status == status, action
    assert services.current_lab(user) is None
    assert LabEnvironment.objects.filter(pk=lab.pk).exists()  # history is kept


def test_reset_discards_checkpoints(user):
    lab = services.create_lab(user, "single")
    services.perform(user, lab.id, "checkpoint")
    services.perform(user, lab.id, "reset")
    assert not LabSnapshot.objects.exists()


def test_action_not_allowed_in_state(user):
    lab = services.create_lab(user, "single")
    with pytest.raises(services.LabError):
        services.perform(user, lab.id, "pause")


def test_other_users_cannot_touch_a_lab(client, user, other_user):
    lab = services.create_lab(user, "single")
    with pytest.raises(LabEnvironment.DoesNotExist):
        services.perform(other_user, lab.id, "destroy")
    client.force_login(other_user)
    assert client.post(reverse("labs:action", args=[lab.id, "destroy"])).status_code == 404
    lab.refresh_from_db()
    assert lab.status == Status.STOPPED


def test_actions_require_post(auth_client, user):
    lab = services.create_lab(user, "single")
    assert auth_client.get(reverse("labs:action", args=[lab.id, "destroy"])).status_code == 405


def test_limits(user, settings):
    settings.RHCSA_LAB_LIMITS = {**settings.RHCSA_LAB_LIMITS, "max_disk_gib": 5}
    with pytest.raises(services.LabError, match="resource limits"):
        services.create_lab(user, "storage")
    assert not LabEnvironment.objects.exists()


def test_provider_failure_is_not_a_learner_failure(user, monkeypatch):
    def explode(*args, **kwargs):
        raise ProviderError("host on fire")
    monkeypatch.setattr(DevelopmentProvider, "create_vm", explode)
    with pytest.raises(services.LabError, match="does not count against you"):
        services.create_lab(user, "single")
    lab = services.current_lab(user)
    assert lab.status == Status.ERROR and lab.machines.count() == 1
    assert services.perform(user, lab.id, "destroy").status == Status.DESTROYED


def test_failed_action_is_recorded(user, monkeypatch):
    lab = services.create_lab(user, "single")
    monkeypatch.setattr(DevelopmentProvider, "start_vm",
                        lambda self, ref: (_ for _ in ()).throw(ProviderError("boom")))
    with pytest.raises(services.LabError):
        services.perform(user, lab.id, "start")
    lab.refresh_from_db()
    assert lab.status == Status.ERROR and lab.last_error == "boom"


def test_cleanup_removes_only_expired_labs(user, other_user):
    old = services.create_lab(user, "single")
    fresh = services.create_lab(other_user, "single")
    LabEnvironment.objects.filter(pk=old.pk).update(expires_at=timezone.now() - dt.timedelta(minutes=1))
    assert services.cleanup_expired() == (1, 0)
    fresh.refresh_from_db()
    assert fresh.status == Status.STOPPED


def test_unavailable_platform_creates_nothing(auth_client, settings):
    settings.RHCSA_PROVIDER = "libvirt"
    body = auth_client.get(reverse("labs:home")).content.decode()
    assert "Labs are unavailable" in body and "disabled" in body
    auth_client.post(reverse("labs:create"), {"profile": "single"})
    assert not LabEnvironment.objects.exists()


def test_web_flow_labels_simulation(auth_client):
    auth_client.post(reverse("labs:create"), {"profile": "storage"})
    body = auth_client.get(reverse("labs:home")).content.decode()
    assert "Simulated, not a Linux machine" in body
