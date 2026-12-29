"""Slow down password guessing. Uses the process cache: enough for one app process."""
from django.core.cache import cache

LIMIT = 5
LOCK_SECONDS = 300


class LoginThrottle:
    def __init__(self, request, username):
        address = request.META.get("REMOTE_ADDR", "") if request else ""
        self.key = f"login-failures:{address}:{username.casefold()[:150]}"

    def locked(self):
        return cache.get(self.key, 0) >= LIMIT

    def record_failure(self):
        cache.set(self.key, cache.get(self.key, 0) + 1, LOCK_SECONDS)

    def reset(self):
        cache.delete(self.key)
