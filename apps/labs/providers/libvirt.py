"""Client for labd, the service that will own libvirt (Milestone 1B).

The same client serves a local and a remote KVM host: it speaks to a Unix socket,
which for a remote host is forwarded over SSH. Until labd exists every operation
reports that the platform is unavailable.
"""
from .base import ProviderUnavailable, Readiness, VirtualizationProvider

NOT_BUILT = "The libvirt lab service (labd) is not built yet. It is Milestone 1B."


class LibvirtProvider(VirtualizationProvider):
    name = "libvirt"
    is_simulated = False

    def __init__(self, socket_path: str):
        self.socket_path = socket_path

    def check_readiness(self):
        return Readiness(False, NOT_BUILT)

    def _unavailable(self, *args, **kwargs):
        raise ProviderUnavailable(NOT_BUILT)

    list_base_images = create_vm = start_vm = stop_vm = restart_vm = _unavailable
    pause_vm = resume_vm = inspect_vm = attach_disk = attach_interface = _unavailable
    create_checkpoint = restore_checkpoint = destroy_vm = _unavailable
    connection_info = resource_usage = collect_facts = _unavailable
