import pytest
from django.core.cache import cache

from apps.accounts.services import get_profile
from apps.curriculum.services import import_curriculum
from apps.labs.providers import development

PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(autouse=True)
def clean_process_state():
    cache.clear()
    development._MEMORY.clear()


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user("learner", password=PASSWORD)


@pytest.fixture
def other_user(django_user_model):
    return django_user_model.objects.create_user("someone", password=PASSWORD)


@pytest.fixture
def profile(user):
    return get_profile(user)


@pytest.fixture
def auth_client(client, user):
    client.force_login(user)
    return client


@pytest.fixture
def curriculum(db):
    return import_curriculum()[0]
