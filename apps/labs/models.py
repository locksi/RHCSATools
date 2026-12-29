import uuid

from django.conf import settings
from django.db import models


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
    profile_key = models.CharField(max_length=40)
    provider = models.CharField(max_length=20)
    environment_type = models.CharField(max_length=12, choices=EnvironmentType)
    status = models.CharField(max_length=10, choices=Status, default=Status.CREATING)
    last_error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            fields=["owner"], condition=~models.Q(status="destroyed"), name="one_live_lab_per_owner")]

    @property
    def is_simulated(self):
        return self.environment_type == EnvironmentType.SIMULATED


class VirtualMachine(models.Model):
    lab = models.ForeignKey(LabEnvironment, on_delete=models.CASCADE, related_name="machines")
    name = models.CharField(max_length=30)
    image_id = models.CharField(max_length=60)
    vcpus = models.PositiveSmallIntegerField()
    memory_mib = models.PositiveIntegerField()
    disks = models.JSONField(default=list)
    state = models.CharField(max_length=10)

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
