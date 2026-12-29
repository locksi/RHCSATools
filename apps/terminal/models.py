"""Authorization records for terminals. No input, output or secret is ever stored here."""
import uuid

from django.conf import settings
from django.db import models


class TerminalTicket(models.Model):
    """Permission to open one WebSocket, once, within a few seconds."""
    token_hash = models.CharField(max_length=64, unique=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    session_hash = models.CharField(max_length=64)  # binds the ticket to one signed-in browser
    lab = models.ForeignKey("labs.LabEnvironment", on_delete=models.CASCADE, related_name="+")
    machine_id = models.BigIntegerField()  # a rebuilt machine gets a new row, so old tickets die
    port = models.CharField(max_length=8)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class TerminalSession(models.Model):
    """One open terminal connection, kept for limits, revocation and history."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    lab = models.ForeignKey("labs.LabEnvironment", on_delete=models.CASCADE, related_name="terminals")
    machine_id = models.BigIntegerField()
    port = models.CharField(max_length=8)
    opened_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    seen_at = models.DateTimeField()  # heartbeat of the server side of the connection
    closed_at = models.DateTimeField(null=True)
    close_reason = models.CharField(max_length=40, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "closed_at"])]
