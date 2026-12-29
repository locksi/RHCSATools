"""Who may open a terminal and when it must close. The console itself is tested elsewhere."""
import datetime as dt
import json

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.labs import services as labs
from apps.labs.models import EnvironmentType, LabEnvironment, LabJob, VirtualMachine
from apps.terminal import services
from apps.terminal.models import TerminalSession, TerminalTicket
from apps.terminal.websocket import origin_allowed

pytestmark = pytest.mark.django_db


@pytest.fixture
def lab(user):
    """A lab the database believes is real. Nothing is built: these are authorization tests."""
    lab = LabEnvironment.objects.create(
        owner=user, profile_key="single", provider="libvirt", environment_type=EnvironmentType.LIBVIRT,
        status="running", expires_at=timezone.now() + dt.timedelta(hours=1))
    VirtualMachine.objects.create(lab=lab, name="server", vcpus=1, memory_mib=1024, state="running")
    return lab


def issue(user, lab, session="browser-1", port="serial"):
    return services.issue_ticket(user, session, lab.pk, "server", port)


def test_a_ticket_works_once_and_is_stored_only_as_a_hash(user, lab):
    token = issue(user, lab)
    assert not TerminalTicket.objects.filter(token_hash=token).exists()
    session, machine = services.open_session(user, "browser-1", token)
    assert machine == "server" and session.user == user
    with pytest.raises(services.TerminalDenied, match="already used"):
        services.open_session(user, "browser-1", token)


def test_tickets_expire(user, lab):
    token = issue(user, lab)
    TerminalTicket.objects.update(expires_at=timezone.now() - dt.timedelta(seconds=1))
    with pytest.raises(services.TerminalDenied, match="expired"):
        services.open_session(user, "browser-1", token)


def test_a_ticket_is_bound_to_its_user_and_browser_session(user, other_user, lab):
    token = issue(user, lab)
    for who, session in [(other_user, "browser-1"), (user, "another-browser"), (user, "")]:
        with pytest.raises(services.TerminalDenied):
            services.open_session(who, session, token)
    assert services.open_session(user, "browser-1", token)


def test_another_learner_cannot_get_a_ticket(other_user, lab):
    with pytest.raises(services.TerminalDenied, match="not available"):
        services.issue_ticket(other_user, "b", lab.pk, "server", "serial")


@pytest.mark.parametrize("port,machine", [("ttyS0", "server"), ("serial", "client")])
def test_only_known_machines_and_ports(user, lab, port, machine):
    with pytest.raises(services.TerminalDenied):
        services.issue_ticket(user, "b", lab.pk, machine, port)


def test_tickets_are_rate_limited(user, lab, settings):
    settings.RHCSA_TERMINAL = {**settings.RHCSA_TERMINAL, "tickets_per_minute": 3}
    for _ in range(3):
        issue(user, lab)
    with pytest.raises(services.TerminalDenied, match="Too many"):
        issue(user, lab)


def test_open_terminals_are_limited_and_the_newest_takes_a_console(user, lab, settings):
    settings.RHCSA_TERMINAL = {**settings.RHCSA_TERMINAL, "sessions_per_user": 2}
    first, _ = services.open_session(user, "browser-1", issue(user, lab))
    second, _ = services.open_session(user, "browser-1", issue(user, lab))  # same console, newer tab
    first.refresh_from_db()
    assert first.close_reason == "taken over" and second.closed_at is None
    services.open_session(user, "browser-1", issue(user, lab, port="tab1"))
    with pytest.raises(services.TerminalDenied, match="Too many open"):
        services.open_session(user, "browser-1", issue(user, lab, port="tab2"))


def signed_in_session(client, user):
    client.force_login(user)
    return client.session.session_key


@pytest.mark.parametrize("change,message", [
    (lambda lab: LabEnvironment.objects.update(status="destroyed"), "destroyed"),
    (lambda lab: LabEnvironment.objects.update(expires_at=timezone.now()), "expired"),
    (lambda lab: LabEnvironment.objects.update(status="stopped"), "powered off"),
    (lambda lab: LabJob.objects.create(lab=lab, owner=lab.owner, operation="reset", timeout_seconds=1), "reset"),
    (lambda lab: LabJob.objects.create(lab=lab, owner=lab.owner, operation="destroy", timeout_seconds=1), "destroyed"),
    (lambda lab: LabJob.objects.create(lab=lab, owner=lab.owner, operation="restore", timeout_seconds=1), "reset"),
    (lambda lab: VirtualMachine.objects.all().delete(), "replaced"),
    (lambda lab: type(lab.owner).objects.update(is_active=False), "access"),
    (lambda lab: TerminalSession.objects.update(expires_at=timezone.now()), "authorization expired"),
])
def test_open_terminals_are_revoked(client, user, lab, change, message):
    key = signed_in_session(client, user)
    record, _ = services.open_session(user, key, issue(user, lab, key))
    assert services.check_session(record.pk, key) == ""
    change(lab)
    assert message in services.check_session(record.pk, key)


def test_a_restart_keeps_the_console_for_boot_troubleshooting(client, user, lab):
    key = signed_in_session(client, user)
    record, _ = services.open_session(user, key, issue(user, lab, key))
    LabJob.objects.create(lab=lab, owner=user, operation="restart", timeout_seconds=1)
    assert services.check_session(record.pk, key) == ""


def test_signing_out_closes_terminals_and_voids_tickets(client, user, lab):
    key = signed_in_session(client, user)
    record, _ = services.open_session(user, key, issue(user, lab, key))
    spare = issue(user, lab, key, "tab1")
    client.post(reverse("accounts:logout"))
    assert "signed out" in services.check_session(record.pk, key)
    with pytest.raises(services.TerminalDenied):
        services.open_session(user, key, spare)


def test_the_ticket_endpoint_needs_csrf_and_never_caches(client, user, lab):
    from django.test import Client

    strict = Client(enforce_csrf_checks=True)
    strict.force_login(user)
    body = json.dumps({"lab": str(lab.pk), "machine": "server", "port": "serial"})
    assert strict.post(reverse("terminal:ticket"), body, content_type="application/json").status_code == 403
    client.force_login(user)
    response = client.post(reverse("terminal:ticket"), body, content_type="application/json")
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    assert client.get(reverse("terminal:ticket")).status_code == 405


def test_a_simulated_lab_has_no_terminal(user, client):
    client.force_login(user)
    simulated = labs.create_lab(user, "single", start=True)
    with pytest.raises(services.TerminalDenied, match="simulated"):
        services.issue_ticket(user, "b", simulated.pk, "server", "serial")


@pytest.mark.parametrize("headers,allowed", [
    ({"origin": "http://lab.example", "host": "lab.example"}, True),
    ({"origin": "https://lab.example:8443", "host": "lab.example:8443"}, True),
    ({"origin": "http://evil.example", "host": "lab.example"}, False),
    ({"origin": "http://evil.example", "host": "evil.example"}, False),  # DNS rebinding
    ({"origin": "null", "host": "lab.example"}, False),
    ({"host": "lab.example"}, False),
])
def test_origin_must_be_this_site(settings, headers, allowed):
    settings.ALLOWED_HOSTS, settings.CSRF_TRUSTED_ORIGINS = ["lab.example"], []
    assert origin_allowed(headers) is allowed
