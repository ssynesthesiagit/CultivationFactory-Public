"""Recorded feature acquisition shared by table advancement and combat compilation.

The engine records no acquisition policy (STRIPALL), so no feature can be
acquired through this seam and compiler admission keeps every record unchanged.
The owner records the actual access source; no Aspect or sibling is granted.
"""
from __future__ import annotations


def display_name(feature_id):
    """Player-facing name for a recorded acquisition."""
    return str(feature_id).rsplit('.', 1)[-1].replace('_', ' ').title()


def acquire(sheet, feature_id, source):
    """Owner/GM authoring operation; with no recorded policy it always refuses."""
    raise ValueError('This feature has no recorded acquisition policy.')


def admit(ids, sheet, diagnostics):
    """General compiler admission; unregistered records keep their old behavior."""
    return list(ids)
