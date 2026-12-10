"""Non-sphere authority package exports.

Keep the service import lazy so a submodule import (the pinned Bible reader in
``subpath_excerpts``, for one) does not load the full authority service stack.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .service import NonSphereAuthorityService

__all__ = ["NonSphereAuthorityService"]


def __getattr__(name: str):
    if name == "NonSphereAuthorityService":
        from .service import NonSphereAuthorityService

        return NonSphereAuthorityService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
