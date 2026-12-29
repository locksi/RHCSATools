"""Web application to labd over the socket, on a fake hypervisor. Simulated, not KVM evidence."""
import datetime as dt

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.labs import jobs, services
from apps.labs.models import LabEnvironment, LabJob, LabPolicy

pytestmark = [pytest.mark.django_db, pytest.mark.simulated]
Status, Job = LabEnvironment.Status, LabJob.Status


@pytest.fixture
def queued(settings, real_lab_settings):
    """Jobs wait for the worker, as in production."""
    settings.RHCSA_JOBS_INLINE = False
    return real_lab_settings


def work():
    call_command("lab_worker", once=True)


def test_full_lifecycle_through_the_provider(user, real_lab_settings):
    host = real_lab_settings.host
    lab = services.create_lab(user, "storage", start=True)
    assert lab.status == Status.RUNNING and lab.environment_label.startswith("Real AlmaLinux 10.0")
    assert lab.machines.get().address == "10.66.0.11"
    for action, expected in [("pause", Status.PAUSED), ("resume", Status.RUNNING),
                             ("restart", Status.RUNNING), ("stop", Status.STOPPED),
                             ("checkpoint", Status.STOPPED), ("restore", Status.STOPPED),
                             ("reset", Status.STOPPED), ("start", Status.RUNNING),
                             ("destroy", Status.DESTROYED)]:
        assert services.perform(user, lab.id, action).status == expected, action
    assert not host.domains and not host.networks
    assert LabJob.objects.filter(lab=lab, status=Job.SUCCEEDED).count() == 10  # history is kept


def test_a_boot_that_never_finishes_fails_and_cleans_up(user, real_lab_settings, settings):
    real_lab_settings.host.boots = False
    settings.RHCSA_BOOT_TIMEOUT_SECONDS = 0
    with pytest.raises(services.LabError, match="login prompt"):
        services.create_lab(user, "single", start=True)
    assert not real_lab_settings.host.domains
    assert services.current_lab(user).status == Status.ERROR


def test_retry_rebuilds_after_a_failure(user, real_lab_settings):
    real_lab_settings.host.fail_on = {"define"}
    with pytest.raises(services.LabError):
        services.create_lab(user, "single")
    failed = LabJob.objects.get()
    assert failed.status == Job.FAILED and failed.attempts == 3
    real_lab_settings.host.fail_on = set()
    assert services.retry(user, failed.id).status == Status.STOPPED
    assert failed.lab.jobs.count() == 2


def test_a_missing_checkpoint_leaves_the_lab_usable(user, real_lab_settings):
    lab = services.create_lab(user, "single")
    with pytest.raises(services.LabError, match="no checkpoint"):
        services.perform(user, lab.id, "restore")
    lab.refresh_from_db()
    assert lab.status == Status.STOPPED


def test_service_unavailable(user, auth_client, real_lab_settings):
    real_lab_settings.stop()
    with pytest.raises(services.LabError, match="Cannot reach labd"):
        services.create_lab(user, "single")
    assert not LabEnvironment.objects.exists()
    assert b"Labs are unavailable" in auth_client.get(reverse("labs:home")).content
    assert auth_client.get(reverse("labs:platform")).status_code == 200
    real_lab_settings.start()


def test_no_registered_image(user, real_lab_settings):
    real_lab_settings.service.images.remove("alma-test")
    with pytest.raises(services.LabError, match="Base images"):
        services.create_lab(user, "single")


def test_resource_profile_limits(user, other_user, real_lab_settings):
    policy = LabPolicy.load()
    policy.profile = "low"
    policy.save()
    lab = services.create_lab(user, "single")
    assert lab.machines.get().memory_mib == 1536
    with pytest.raises(services.LabError, match="Resource limits"):
        services.create_lab(other_user, "single")


def test_double_submission_creates_one_lab(auth_client, user, queued):
    for _ in range(2):
        auth_client.post(reverse("labs:create"), {"profile": "single", "start": "1"})
    assert LabEnvironment.objects.count() == 1 and LabJob.objects.count() == 1
    body = auth_client.get(reverse("labs:status")).content.decode()
    assert "hx-get" in body and "Waiting for the worker" in body
    work()
    response = auth_client.get(reverse("labs:status"))
    assert response["HX-Refresh"] == "true" and "Running" in response.content.decode()


def test_one_active_job_per_lab(user, queued):
    lab = services.create_lab(user, "single")
    with pytest.raises(services.LabError, match="already running"):
        services.perform(user, lab.id, "destroy")
    with pytest.raises(IntegrityError), transaction.atomic():
        jobs.enqueue(lab, "start")


def test_cancelling_a_queued_creation_leaves_nothing(user, queued):
    lab = services.create_lab(user, "single")
    services.cancel(user, lab.jobs.get().id)
    lab.refresh_from_db()
    assert lab.status == Status.DESTROYED and not queued.host.domains


def test_cancelling_a_queued_reset_keeps_the_lab(user, queued):
    lab = services.create_lab(user, "single")
    work()
    services.perform(user, lab.id, "reset")
    services.cancel(user, lab.jobs.filter(status=Job.QUEUED).get().id)
    lab.refresh_from_db()
    assert lab.status == Status.STOPPED and len(queued.host.domains) == 1


def test_cancelling_a_running_job_cleans_up(user, queued):
    services.create_lab(user, "single")
    job = jobs.claim("test")
    services.cancel(user, job.id)
    assert jobs.execute(job).status == Job.CANCELLED
    assert not queued.host.domains


def test_job_timeout(user, queued):
    lab = services.create_lab(user, "single")
    LabJob.objects.update(timeout_seconds=0)
    work()
    assert lab.jobs.get().status == Job.TIMED_OUT and not queued.host.domains


def test_a_job_abandoned_by_a_dead_worker_is_finished_by_the_next(user, queued):
    lab = services.create_lab(user, "single", start=True)
    job = jobs.claim("doomed")  # the worker dies here, part way through
    queued.service.create_network("tests", str(lab.id))
    LabJob.objects.filter(pk=job.pk).update(heartbeat_at=timezone.now() - dt.timedelta(hours=1))
    work()  # recovers it; the retry waits briefly
    LabJob.objects.filter(pk=job.pk).update(run_after=timezone.now())
    work()
    job.refresh_from_db()
    lab.refresh_from_db()
    assert job.status == Job.SUCCEEDED and job.attempts == 2 and lab.status == Status.RUNNING


def test_repeated_crashes_give_up_and_clean_up(user, queued):
    lab = services.create_lab(user, "single")
    for _ in range(3):
        LabJob.objects.update(run_after=timezone.now())
        job = jobs.claim("doomed")
        LabJob.objects.filter(pk=job.pk).update(heartbeat_at=timezone.now() - dt.timedelta(hours=1))
        assert jobs.recover_stale() == 1
    lab.refresh_from_db()
    assert lab.jobs.get().status == Job.FAILED and lab.status == Status.ERROR


def test_only_one_worker_gets_a_job(user, queued):
    services.create_lab(user, "single")
    assert jobs.claim("a") is not None and jobs.claim("b") is None


def test_orphans_are_removed_and_live_labs_kept(user, real_lab_settings):
    lab = services.create_lab(user, "single")
    real_lab_settings.service.create_network("tests", "11111111-1111-4111-8111-111111111111")
    assert services.remove_orphans() == 1
    assert len(real_lab_settings.host.networks) == 1 and lab.machines.count() == 1


def test_idle_labs_are_powered_off(user, real_lab_settings):
    lab = services.create_lab(user, "single", start=True)
    assert services.stop_idle() == 0
    assert services.stop_idle(timezone.now() + dt.timedelta(hours=2)) == 1
    lab.refresh_from_db()
    assert lab.status == Status.STOPPED


def test_users_cannot_touch_each_others_jobs(client, user, other_user, queued):
    lab = services.create_lab(user, "single")
    job = lab.jobs.get()
    client.force_login(other_user)
    for name in ("labs:cancel_job", "labs:retry_job"):
        assert client.post(reverse(name, args=[job.id])).status_code == 404
    job.refresh_from_db()
    assert job.status == Job.QUEUED


def test_a_simulated_lab_is_never_run_on_the_real_provider(user, settings, labd):
    lab = services.create_lab(user, "single")  # simulated
    settings.RHCSA_PROVIDER = "libvirt"
    services.perform(user, lab.id, "start")
    assert lab.is_simulated and not labd.host.domains


def test_an_exercise_waits_for_the_guest_to_confirm_its_setup(user, real_lab_settings):
    from apps.exercises import services as exercises

    attempt = exercises.start(user, "independent", "lvm", 2)
    assert attempt.setup_state == "ready" and attempt.environment_type == "libvirt"
    lines = [line.split()[0] for _, line in real_lab_settings.host.channel_lines]
    assert lines == ["status", "collect"]  # confirmed first, then the starting state is recorded


@pytest.mark.parametrize("reply,message", [("status missing lvcreate", "lvcreate"),
                                           ("status failed at step 4", "could not be prepared")])
def test_a_failed_setup_is_an_infrastructure_failure_not_an_attempt(user, real_lab_settings, reply, message):
    from apps.exercises import services as exercises
    from apps.exercises.models import Attempt

    real_lab_settings.host.setup = reply
    with pytest.raises(exercises.ExerciseError, match=message):
        exercises.start(user, "independent", "lvm", 1)
    attempt = Attempt.objects.get()
    assert attempt.status == Attempt.Status.INFRASTRUCTURE and attempt.setup_state == "failed"
    assert not real_lab_settings.host.domains
