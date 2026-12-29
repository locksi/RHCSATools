"""Who may open a terminal, and whether an open one may stay open."""
import datetime as dt
import hashlib
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.labs.models import LabEnvironment, LabJob, VirtualMachine
from labd.guest import PORTS

from .models import TerminalSession, TerminalTicket

#: A queued or running operation of these kinds closes terminals at once.
REVOKING_JOBS = ("reset", "destroy", "restore", "stop")


class TerminalDenied(Exception):
    """The message is safe to show to the learner."""


def limits():
    return settings.RHCSA_TERMINAL


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _usable_machine(user, lab_id, machine_name):
    """The learner's own live machine, or TerminalDenied. Someone else's lab looks like no lab."""
    machine = VirtualMachine.objects.select_related("lab").filter(
        lab_id=lab_id, name=machine_name, lab__owner=user).first()
    problem = revocation_reason(user, machine.lab_id, machine.pk) if machine else "That machine is not available."
    if problem:
        raise TerminalDenied(problem)
    return machine


def revocation_reason(user, lab_id, machine_id) -> str:
    """Empty while the user may use this machine."""
    lab = LabEnvironment.objects.filter(pk=lab_id, owner=user).first()
    if not user.is_active or lab is None:
        return "You no longer have access to this lab."
    if lab.status == LabEnvironment.Status.DESTROYED:
        return "The lab has been destroyed."
    if lab.expires_at <= timezone.now():
        return "The lab has expired."
    if lab.is_simulated:
        return "This lab is simulated: there is no machine to open a terminal on."
    if lab.jobs.filter(status__in=LabJob.ACTIVE, operation__in=REVOKING_JOBS).exists():
        return "The lab is being reset, stopped or destroyed."
    if not VirtualMachine.objects.filter(pk=machine_id, lab=lab).exists():
        return "The machine was replaced."
    booting = lab.jobs.filter(status__in=LabJob.ACTIVE, operation__in=("create", "start", "restart")).exists()
    if lab.status == LabEnvironment.Status.STOPPED and not booting:
        return "The machine is powered off."
    return ""


def issue_ticket(user, session_key, lab_id, machine_name, port) -> str:
    if port not in PORTS:
        raise TerminalDenied("Unknown terminal.")
    if not session_key:
        raise TerminalDenied("Sign in again.")
    now = timezone.now()
    recent = TerminalTicket.objects.filter(user=user, created_at__gt=now - dt.timedelta(minutes=1)).count()
    if recent >= limits()["tickets_per_minute"]:
        raise TerminalDenied("Too many connection attempts. Wait a moment.")
    machine = _usable_machine(user, lab_id, machine_name)
    TerminalTicket.objects.filter(expires_at__lt=now - dt.timedelta(minutes=2)).delete()
    token = secrets.token_urlsafe(32)
    TerminalTicket.objects.create(
        token_hash=digest(token), user=user, session_hash=digest(session_key), lab=machine.lab,
        machine_id=machine.pk, port=port, expires_at=now + dt.timedelta(seconds=limits()["ticket_seconds"]))
    return token


def open_session(user, session_key, token):
    """Spend a ticket. Returns (session record, VM reference fields)."""
    now = timezone.now()
    if not isinstance(token, str) or not 20 <= len(token) <= 100:
        raise TerminalDenied("Invalid ticket.")
    with transaction.atomic():
        # The conditional update is the single-use guarantee: only one caller can win it.
        spent = TerminalTicket.objects.filter(
            token_hash=digest(token), user=user, session_hash=digest(session_key or ""),
            used_at__isnull=True, expires_at__gt=now).update(used_at=now)
        if not spent:
            raise TerminalDenied("The ticket has expired or was already used.")
        ticket = TerminalTicket.objects.get(token_hash=digest(token))
        machine = VirtualMachine.objects.select_related("lab").filter(pk=ticket.machine_id).first()
        if machine is None:
            raise TerminalDenied("The machine was replaced.")
        _usable_machine(user, ticket.lab_id, machine.name)
        live = TerminalSession.objects.filter(
            user=user, closed_at__isnull=True, seen_at__gt=now - dt.timedelta(seconds=15))
        # A newer connection to the same console replaces the older one; two never share it.
        live.filter(lab=ticket.lab, port=ticket.port).update(closed_at=now, close_reason="taken over")
        if live.count() >= limits()["sessions_per_user"]:
            raise TerminalDenied("Too many open terminals. Close one first.")
        session = TerminalSession.objects.create(
            user=user, lab=ticket.lab, machine_id=machine.pk, port=ticket.port, seen_at=now,
            expires_at=min(ticket.lab.expires_at, now + dt.timedelta(seconds=limits()["session_seconds"])))
    return session, machine.name


def check_session(session_id, session_store_key) -> str:
    """Called every second or so for each open terminal. Returns why it must close, or ""."""
    from django.contrib.sessions.models import Session

    session = TerminalSession.objects.select_related("user").filter(pk=session_id).first()
    if session is None:
        return "revoked"
    if session.closed_at:
        return session.close_reason or "revoked"
    now = timezone.now()
    if not Session.objects.filter(session_key=session_store_key, expire_date__gt=now).exists():
        return "You were signed out."
    if session.expires_at <= now:
        return "The terminal authorization expired. Reconnect."
    reason = revocation_reason(session.user, session.lab_id, session.machine_id)
    if not reason:
        TerminalSession.objects.filter(pk=session.pk).update(seen_at=now)
    return reason


def close_session(session_id, reason):
    TerminalSession.objects.filter(pk=session_id, closed_at__isnull=True).update(
        closed_at=timezone.now(), close_reason=reason[:40])


def mark_activity(lab_id):
    """Keyboard input keeps a lab from being stopped as idle. Only the time is kept."""
    LabEnvironment.objects.filter(pk=lab_id).update(last_activity_at=timezone.now())


def revoke_on_logout(sender, request, user, **kwargs):
    if user is not None:
        TerminalSession.objects.filter(user=user, closed_at__isnull=True).update(
            closed_at=timezone.now(), close_reason="You were signed out.")
        TerminalTicket.objects.filter(user=user).delete()
