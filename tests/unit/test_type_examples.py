"""Command examples can be typed into a free practice terminal, and only there."""

import pytest
from django.urls import reverse

from apps.exercises import services
from apps.exercises.models import Attempt

pytestmark = pytest.mark.django_db


def test_examples_are_offered_only_in_free_practice(client, user):
    client.force_login(user)
    free = services.start(user, Attempt.Mode.FREE)
    page = client.get(reverse("exercises:workspace", args=[free.pk]) + "?command=ls").content.decode()
    assert 'data-type="' in page and "Nothing runs until you press Enter" in page
    services.end(user, free, done=False)
    graded = services.start(user, Attempt.Mode.INDEPENDENT, "tools", 1, seed=1)
    page = client.get(reverse("exercises:workspace", args=[graded.pk]) + "?command=ls").content.decode()
    assert 'data-type="' not in page


def test_the_catalogue_can_be_narrowed_to_a_skill(client, user, curriculum):
    client.force_login(user)
    page = client.get(reverse("exercises:catalogue") + "?skill=selinux.booleans").content.decode()
    assert "Exercises that grade this skill" in page and 'name="scenario" value="boolean-on"' in page
