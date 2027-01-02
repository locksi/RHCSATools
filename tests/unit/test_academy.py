import pytest
from django.urls import reverse

from apps.academy import content, typed
from apps.academy.models import DrillAnswer, LessonProgress
from apps.exercises.models import RecallLog
from apps.grading.models import Evidence


def test_course_and_command_reference_are_valid():
    assert content.validate() == []


def test_search_needs_every_word():
    assert any(x["id"] == "access-control-lists" for x in content.search("mask acl")["lessons"])
    assert content.search("mask zzzz") == {"lessons": [], "commands": []}


@pytest.mark.parametrize("typed_text,ok", [
    ("sudo lvextend -r -L +2G /dev/vgdata/lvdata", True),
    ("lvextend -L +2G -r /dev/vgdata/lvdata", True),
    ("lvextend -rL +2G /dev/vgdata/lvdata", True),
    ("lvextend -r -L 2G /dev/vgdata/lvdata", False),
    ("lvextend -L +2G /dev/vgdata/lvdata", False),
    ("lvextend -r -L +2G /dev/vgdata/lvdata; rm -rf /", False),
])
def test_typed_commands_are_compared_as_text(typed_text, ok):
    command = content.commands()["lvextend"]
    assert typed.matches(typed_text, ["sudo lvextend -r -L +2G /dev/vgdata/lvdata"], command) is ok


@pytest.mark.django_db
def test_every_academy_page_renders(auth_client):
    urls = [reverse("academy:home"), reverse("academy:home") + "?q=fstab", reverse("academy:commands"),
            reverse("academy:practise")]
    urls += [reverse("academy:lesson", args=[slug]) for slug in content.lessons()]
    urls += [reverse("academy:command", args=[name]) for name in content.commands()]
    for url in urls:
        assert auth_client.get(url).status_code == 200, url


@pytest.mark.django_db
def test_reading_and_completing_never_count_as_skill(auth_client, user):
    url = reverse("academy:lesson", args=["swap-space"])
    auth_client.get(url)
    update = reverse("academy:update", args=["swap-space"])
    auth_client.post(update, {"action": "complete"})
    auth_client.post(update, {"action": "bookmark"})
    auth_client.post(update, {"action": "place", "part": "remember"})
    auth_client.post(reverse("grading:recall"), {"key": "swap-space:1", "rating": "3", "next": "//evil.example"})
    record = LessonProgress.objects.get(user=user, lesson="swap-space")
    assert record.completed_at and record.bookmarked and record.position == "remember"
    assert RecallLog.objects.filter(user=user, key="swap-space:1").exists()
    assert not Evidence.objects.filter(user=user).exists()


@pytest.mark.django_db
def test_recall_rating_ignores_unknown_cards_and_outside_redirects(auth_client):
    answer = auth_client.post(reverse("grading:recall"), {"key": "nope:1", "rating": "3", "next": "https://e.example/"})
    assert answer.status_code == 302 and answer.url.startswith("/")
    assert not RecallLog.objects.exists()


@pytest.mark.django_db
def test_a_drill_answer_is_checked_and_stored(auth_client):
    response = auth_client.post(reverse("academy:practise"), {"drill": "lvextend:1",
                                                              "answer": "sudo lvextend -r -L +2G /dev/vgdata/lvdata"})
    assert "Correct." in response.content.decode()
    assert DrillAnswer.objects.get().correct
