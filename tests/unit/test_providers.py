import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.labs.providers import DevelopmentProvider, LibvirtProvider, get_provider
from apps.labs.providers.base import (
    CapabilityNotSupported,
    DiskSpec,
    InterfaceSpec,
    ProviderError,
    ProviderUnavailable,
    VMRef,
    VMSpec,
    VMState,
)
from apps.labs.providers.development import IMAGE

REF = VMRef("lab-1", "server")


@pytest.fixture(params=["memory", "file"])
def provider(request, tmp_path):
    return DevelopmentProvider(None if request.param == "memory" else tmp_path / "state.json")


def make(provider, ref=REF):
    return provider.create_vm(VMSpec(ref=ref, image_id=IMAGE.id, disks=(DiskSpec("disk1", 10),)))


def test_lifecycle(provider):
    assert make(provider).state == VMState.STOPPED
    assert provider.start_vm(REF).state == VMState.RUNNING
    assert provider.pause_vm(REF).state == VMState.PAUSED
    assert provider.resume_vm(REF).state == VMState.RUNNING
    assert provider.restart_vm(REF).state == VMState.RUNNING
    assert provider.resource_usage(REF).memory_mib == 2048
    assert provider.stop_vm(REF).state == VMState.STOPPED
    assert provider.resource_usage(REF).memory_mib == 0
    provider.destroy_vm(REF)
    provider.destroy_vm(REF)
    assert provider.inspect_vm(REF).state == VMState.MISSING


def test_invalid_transitions(provider):
    make(provider)
    for operation in (provider.pause_vm, provider.resume_vm, provider.restart_vm, provider.stop_vm):
        with pytest.raises(ProviderError):
            operation(REF)


def test_checkpoint_restores_disks(provider):
    make(provider)
    provider.create_checkpoint(REF, "a")
    provider.attach_disk(REF, DiskSpec("disk2", 1))
    provider.attach_interface(REF, InterfaceSpec("nic1"))
    assert [d.name for d in provider.restore_checkpoint(REF, "a").disks] == ["disk1"]
    with pytest.raises(ProviderError):
        provider.restore_checkpoint(REF, "missing")


def test_same_machine_name_in_two_labs_is_separate(provider):
    other = VMRef("lab-2", "server")
    make(provider)
    make(provider, other)
    provider.start_vm(REF)
    provider.destroy_vm(REF)
    assert provider.inspect_vm(other).state == VMState.STOPPED


def test_simulated_machines_cannot_be_graded_or_connected_to(provider):
    make(provider)
    with pytest.raises(CapabilityNotSupported):
        provider.collect_facts(REF, ["lsblk"])
    assert provider.connection_info(REF) == []
    assert provider.is_simulated


def test_libvirt_provider_is_honest_until_labd_exists():
    provider = LibvirtProvider("/nonexistent")
    assert not provider.check_readiness().ready and not provider.is_simulated
    with pytest.raises(ProviderUnavailable):
        provider.start_vm(REF)


@pytest.mark.parametrize("environment", ["production", "integration", "base"])
def test_simulation_is_refused_outside_development(settings, environment):
    settings.RHCSA_ENV = environment
    with pytest.raises(ImproperlyConfigured):
        get_provider("development")
