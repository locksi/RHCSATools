import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from .profiles import DEFAULT_PROFILE, PROFILES


class EnvironmentType(models.TextChoices):
    SIMULATED = "simulated", "Simulated (development only)"
    LIBVIRT = "libvirt", "KVM virtual machine"


class LabEnvironment(models.Model):
    """One disposable lab. Rows are kept after destruction as history."""

    class Status(models.TextChoices):
        CREATING = "creating", "Creating"
        STOPPED = "stopped", "Stopped"
        RUNNING = "running", "Running"
        PAUSED = "paused", "Paused"
        ERROR = "error", "Error"
        DESTROYED = "destroyed", "Ended"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="labs")
    profile_key = models.CharField(max_length=40)  # topology template
    provider = models.CharField(max_length=20)
    host = models.CharField(max_length=40, default="local")
    environment_type = models.CharField(max_length=12, choices=EnvironmentType)
    status = models.CharField(max_length=10, choices=Status, default=Status.CREATING)
    image_id = models.CharField(max_length=60, blank=True)
    distro = models.CharField(max_length=30, blank=True)
    distro_version = models.CharField(max_length=20, blank=True)
    emulated = models.BooleanField(default=False)
    login_password = models.CharField(max_length=64, blank=True)  # disposable, isolated machine only
    setup = models.JSONField(default=dict, blank=True)  # exercise starting state, re-applied on reset
    probe = models.JSONField(default=dict, blank=True)  # what grading looks at, if it is an exercise
    baseline = models.JSONField(default=dict, blank=True)  # those facts before the learner began
    generation = models.PositiveIntegerField(default=0)  # changes when the disks are replaced
    last_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    last_activity_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            fields=["owner"], condition=~models.Q(status="destroyed"), name="one_live_lab_per_owner")]

    @property
    def is_simulated(self):
        return self.environment_type == EnvironmentType.SIMULATED

    @property
    def environment_label(self):
        if self.is_simulated:
            return "Simulated, not a Linux machine"
        names = {"rhel": "RHEL", "almalinux": "AlmaLinux"}
        label = f"Real {names.get(self.distro, self.distro or 'Linux')} {self.distro_version} virtual machine"
        return label + (" (emulated, no KVM)" if self.emulated else "")


class VirtualMachine(models.Model):
    lab = models.ForeignKey(LabEnvironment, on_delete=models.CASCADE, related_name="machines")
    name = models.CharField(max_length=30)
    image_id = models.CharField(max_length=60)
    vcpus = models.PositiveSmallIntegerField()
    memory_mib = models.PositiveIntegerField()
    disks = models.JSONField(default=list)
    state = models.CharField(max_length=10)
    address = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["lab", "name"], name="vm_name_per_lab")]


class LabSnapshot(models.Model):
    machine = models.ForeignKey(VirtualMachine, on_delete=models.CASCADE, related_name="snapshots")
    name = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["machine", "name"], name="snapshot_name")]


class LabJob(models.Model):
    """One background virtualization operation. Kept as the lab's history."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Completed"
        FAILED = "failed", "Failed"
        TIMED_OUT = "timed_out", "Timed out"
        CANCELLED = "cancelled", "Cancelled"

    ACTIVE = (Status.QUEUED, Status.RUNNING)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="lab_jobs")
    lab = models.ForeignKey(LabEnvironment, on_delete=models.CASCADE, related_name="jobs")
    operation = models.CharField(max_length=12)
    params = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=Status, default=Status.QUEUED)
    progress = models.CharField(max_length=200, blank=True)
    error = models.CharField(max_length=300, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=3)
    timeout_seconds = models.PositiveIntegerField()
    cancel_requested = models.BooleanField(default=False)
    worker = models.CharField(max_length=80, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    run_after = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            fields=["lab"], condition=models.Q(status__in=["queued", "running"]),
            name="one_active_job_per_lab")]
        indexes = [models.Index(fields=["status", "run_after"])]

    @property
    def is_active(self):
        return self.status in self.ACTIVE


class LabPolicy(models.Model):
    """The single row holding the learner's chosen resource profile and base image."""

    profile = models.CharField(max_length=10, default=DEFAULT_PROFILE,
                               choices=[(k, v["label"]) for k, v in PROFILES.items()])
    preferred_image = models.CharField(max_length=60, blank=True)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]

    @property
    def limits(self):
        return PROFILES[self.profile]


class HostReadinessReport(models.Model):
    class Source(models.TextChoices):
        LOCAL = "local", "Checked on the web server"
        UPLOADED = "uploaded", "Uploaded from a lab host"

    source = models.CharField(max_length=10, choices=Source)
    verdict = models.CharField(max_length=20)
    report = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
