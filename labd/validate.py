"""Every value that arrives over the socket passes through here."""
import re
import uuid

from .errors import LabdError

NAME = re.compile(r"[a-z][a-z0-9-]{0,29}\Z")
IMAGE_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,59}\Z")


def _fail(what):
    raise LabdError("invalid", f"Invalid {what}")


def name(value, what="name"):
    if not isinstance(value, str) or not NAME.match(value):
        _fail(what)
    return value


def image_id(value):
    if not isinstance(value, str) or not IMAGE_ID.match(value) or ".." in value:
        _fail("image id")
    return value


def lab_id(value):
    """Lab ids are UUIDs, so they are always safe as path and object names."""
    try:
        parsed = str(uuid.UUID(value))
    except (TypeError, ValueError, AttributeError):
        _fail("lab id")
    if parsed != value:
        _fail("lab id")
    return value


def integer(value, low, high, what):
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise LabdError("limit", f"{what} must be between {low} and {high}")
    return value


def password(value):
    if not isinstance(value, str) or not re.match(r"[A-Za-z0-9-]{8,64}\Z", value):
        _fail("password")
    return value
