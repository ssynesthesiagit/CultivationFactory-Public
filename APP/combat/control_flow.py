"""Control-flow signals shared across the engine's transactions and previews.

These lived in combat/ext/__init__.py (the deleted hook framework); they are
engine behaviour, not plug-in registration, and move unchanged. This module
imports nothing from the engine, so any module may import it without a cycle.
"""
from __future__ import annotations

import sys
from contextvars import ContextVar


class ControllerPause(BaseException):
    """Raised by a choice provider to stop a preview until the player has answered (an Ask-me reaction, see
    combat/gate5_service.py _ReactionRequired). It is control flow, not a bug: code that catches Exception to keep a
    broken row or hook from ending a fight must re-raise it, or the player is never asked (owner playtest 2026-09-29:
    Flowing Response was auto-declined by the policy controller because its pause was swallowed as "could not run"). A
    BaseException, so every ``except Exception`` guard lets it through; only throwaway probe engines raise it."""


class CheckpointError(ValueError):
    """A paid checkpoint failed; observational guards must let it roll back."""


RESPONSE_FRAME = ContextVar("combat_response_step", default=None)


class ResponseFailure(CheckpointError):
    """Response provenance shared by gate2_engine and observational dispatch."""

    def __init__(self, source_id, actor_id, step, cause):
        self.source_id, self.actor_id = source_id, actor_id
        self.step, self.cause = step, cause
        super().__init__(f"{step} ({source_id}): {type(cause).__name__}: {cause}")


def response_failure_pending(exc=None):
    """Shared rollback check for invoke and typed_reactions._log_bad_row."""
    return RESPONSE_FRAME.get() is not None or isinstance(exc, ResponseFailure)


class OptionalFollowupTargetConflict(ValueError):
    """More than one plug-in answered the one-owner optional_followup_target seam.

    Transactional: the caller rolls back. A discovery pass that answers prompts
    with a synthetic decline may catch exactly this rejection, because the
    decline can leave another consumer as the only apparent answer; every other
    error still surfaces (combat/gate5_service.py).
    """


_LISTING = {"legal_candidates", "_action_candidates", "_candidates", "_move_candidates", "vetoing_hooks"}


def while_listing() -> bool:
    """Whether the engine is listing legal choices right now: a fight event written then changes every candidate id, so
    every button the table shows would be refused as stale."""
    frame = sys._getframe(1)
    while frame is not None:
        if frame.f_code.co_name in _LISTING:
            return True
        frame = frame.f_back
    return False
