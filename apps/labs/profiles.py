"""Resource profiles.

Memory floor: Red Hat lists 1.5 GiB as the RHEL 10 minimum for x86_64 (local media
installation); 2 GiB is used by default so that dnf and troubleshooting are comfortable.
Each cloud image's own disk size (typically 10 GiB) counts against the storage limit.
"""
PROFILES = {
    "low": {"label": "Low resource", "max_vms": 1, "vm_memory_mib": 1536, "vm_vcpus": 1,
            "max_memory_mib": 2048, "max_vcpus": 2, "max_storage_gib": 40,
            "lifetime_minutes": 120, "idle_minutes": 30},
    "standard": {"label": "Standard", "max_vms": 2, "vm_memory_mib": 2048, "vm_vcpus": 2,
                 "max_memory_mib": 4096, "max_vcpus": 4, "max_storage_gib": 80,
                 "lifetime_minutes": 240, "idle_minutes": 60},
    "high": {"label": "High performance", "max_vms": 4, "vm_memory_mib": 4096, "vm_vcpus": 2,
             "max_memory_mib": 12288, "max_vcpus": 8, "max_storage_gib": 150,
             "lifetime_minutes": 480, "idle_minutes": 120},
}
DEFAULT_PROFILE = "standard"
