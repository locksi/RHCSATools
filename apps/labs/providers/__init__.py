from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .base import ProviderUnavailable, VirtualizationProvider
from .development import DevelopmentProvider
from .libvirt import LibvirtProvider


def get_provider(name: str | None = None, host: str | None = None) -> VirtualizationProvider:
    name = name or settings.RHCSA_PROVIDER
    if name == "libvirt":
        host = host or settings.RHCSA_DEFAULT_HOST
        try:
            config = settings.RHCSA_HOSTS[host]
        except KeyError:
            raise ProviderUnavailable(f"Lab host '{host}' is not configured") from None
        return LibvirtProvider(config["socket"], config["token_file"], settings.RHCSA_INSTANCE_ID)
    if name == "development":
        if settings.RHCSA_ENV not in {"development", "test"}:
            raise ImproperlyConfigured("The simulated provider is only allowed in development and test")
        return DevelopmentProvider(settings.RHCSA_DEV_PROVIDER_STATE)
    raise ImproperlyConfigured(f"Unknown virtualization provider: {name}")
