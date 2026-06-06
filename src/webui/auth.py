"""Authentication seam.

v1 is local single-user, so this is a no-op dependency. It is wired into every
router now so adding real auth later (LAN/multi-user) is a single edit here
rather than a sweep across routes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class User:
    name: str = "local"


def get_current_user() -> User:
    """FastAPI dependency. Always returns the local user for now."""
    return User()
