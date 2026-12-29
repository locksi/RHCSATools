import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import services
from apps.accounts.models import LearnerProfile
from tests.conftest import PASSWORD

pytestmark = pytest.mark.django_db


def test_new_profile_defaults(profile):
    assert profile.weekly_target_hours == 24
    assert sum(services.minutes_by_weekday(profile)) == 24 * 60
    assert profile.exam_target_date is None


def test_profile_is_created_once(user):
    assert services.get_profile(user).pk == services.get_profile(user).pk
    assert LearnerProfile.objects.count() == 1


@pytest.mark.parametrize("total, expected", [
    (15, [("focus", 15)]),
    (25, [("focus", 25)]),
    (60, [("focus", 25), ("break", 5), ("focus", 25), ("break", 5)]),
    (0, []),
])
def test_session_blocks(total, expected):
    blocks = services.session_blocks(total, 25, 5)
    if total == 60:
        # A session never ends on a break.
        expected = [("focus", 25), ("break", 5), ("focus", 25)]
    assert blocks == expected
    assert sum(length for _, length in blocks) <= total


def test_exam_countdown_and_hours(profile):
    today = dt.date(2027, 1, 4)  # a Monday
    profile.exam_target_date = today + dt.timedelta(days=14)
    assert services.days_until_exam(profile, today) == 14
    assert services.weeks_until_exam_hours(profile, today) == 48
    profile.exam_target_date = today
    assert services.weeks_until_exam_hours(profile, today) is None


def test_study_date_uses_jamaica_time():
    # 03:00 UTC is still the previous day in Kingston (UTC-5).
    instant = dt.datetime(2027, 2, 1, 3, 0, tzinfo=dt.UTC)
    assert timezone.localdate(instant) == dt.date(2027, 1, 31)


def test_login_and_logout(client, user):
    response = client.post(reverse("accounts:login"), {"username": "learner", "password": PASSWORD})
    assert response.status_code == 302 and response.url == reverse("analytics:dashboard")
    assert client.post(reverse("accounts:logout")).status_code == 302
    assert client.get(reverse("analytics:dashboard")).status_code == 302


def test_login_is_throttled(client, user):
    url = reverse("accounts:login")
    for _ in range(5):
        client.post(url, {"username": "learner", "password": "wrong"})
    response = client.post(url, {"username": "learner", "password": PASSWORD})
    assert b"Too many failed attempts" in response.content
    assert "_auth_user_id" not in client.session


def test_login_does_not_redirect_off_site(client, user):
    response = client.post(reverse("accounts:login") + "?next=https://example.com/",
                           {"username": "learner", "password": PASSWORD})
    assert response.url == reverse("analytics:dashboard")


def test_save_exam_target(auth_client, profile):
    date = timezone.localdate() + dt.timedelta(days=45)
    response = auth_client.post(reverse("accounts:settings"), {
        "form": "exam", "exam_target_date": date.isoformat(), "exam_date_provisional": "on"})
    assert response.status_code == 302
    profile.refresh_from_db()
    assert profile.exam_target_date == date and profile.exam_date_provisional


def test_past_exam_date_is_rejected(auth_client, profile):
    response = auth_client.post(reverse("accounts:settings"),
                                {"form": "exam", "exam_target_date": "2020-01-01"})
    assert b"Choose today or a later date" in response.content
    profile.refresh_from_db()
    assert profile.exam_target_date is None


def test_save_availability(auth_client, profile):
    data = {"form": "availability", "weekly_target_hours": 10, **{f"day_{d}": 90 for d in range(7)}}
    assert auth_client.post(reverse("accounts:settings"), data).status_code == 302
    profile.refresh_from_db()
    assert services.minutes_by_weekday(profile) == [90] * 7
    assert profile.weekly_target_hours == 10


def test_impossible_availability_is_rejected(auth_client, profile):
    data = {"form": "availability", "weekly_target_hours": 10, **{f"day_{d}": 5000 for d in range(7)}}
    assert auth_client.post(reverse("accounts:settings"), data).status_code == 200
    assert sum(services.minutes_by_weekday(profile)) == 1440


def test_preferences_validation(auth_client, profile):
    data = {"form": "preferences", "theme": "light", "default_session_minutes": 120,
            "max_session_minutes": 60, "focus_block_minutes": 25, "break_minutes": 5,
            "max_review_share": 35}
    assert b"Cannot exceed the maximum" in auth_client.post(reverse("accounts:settings"), data).content
    data["default_session_minutes"] = 45
    assert auth_client.post(reverse("accounts:settings"), data).status_code == 302


def test_theme_is_saved_and_rendered(auth_client, profile):
    response = auth_client.post(reverse("accounts:theme"), {"theme": "light"},
                                headers={"X-Requested-With": "fetch"})
    assert response.status_code == 204 and response.cookies["theme"].value == "light"
    assert b'data-theme="light"' in auth_client.get(reverse("analytics:dashboard")).content
    auth_client.post(reverse("accounts:theme"), {"theme": "<script>"})
    profile.refresh_from_db()
    assert profile.theme == "light"


def test_qualifications_belong_to_their_owner(auth_client, profile, other_user):
    auth_client.post(reverse("accounts:profile"), {
        "form": "qualification", "title": "BSc ICT", "institution": "", "year": 2020})
    item = profile.qualifications.get()
    foreign = services.get_profile(other_user).qualifications.create(title="Other")
    assert auth_client.post(reverse("accounts:delete_qualification", args=[foreign.pk])).status_code == 404
    assert auth_client.post(reverse("accounts:delete_qualification", args=[item.pk])).status_code == 302
    assert not profile.qualifications.exists()


def test_todays_session_uses_the_default_length_within_availability(profile):
    monday = dt.date(2027, 1, 4)
    assert services.todays_minutes(profile, monday) == 60
    assert services.todays_minutes(profile, monday + dt.timedelta(days=6)) == 0
    profile.availability.filter(weekday=0).update(minutes=30)
    assert services.todays_minutes(profile, monday) == 30
