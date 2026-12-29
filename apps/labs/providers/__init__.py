from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .base import VirtualizationProvider
from .development import DevelopmentProvider
from .libvirt import LibvirtProvider


def get_provider(name: str | None = None) -> VirtualizationProvider:
    name = name or settings.RHCSA_PROVIDER
    if name == "libvirt":
        return LibvirtProvider(settings.RHCSA_LABD_SOCKET)
    if name == "development":
        if settings.RHCSA_ENV not in {"development", "test"}:
            raise ImproperlyConfigured("The simulated provider is only allowed in development and test")
        return DevelopmentProvider(settings.RHCSA_DEV_PROVIDER_STATE)
    raise ImproperlyConfigured(f"Unknown virtualization provider: {name}")
