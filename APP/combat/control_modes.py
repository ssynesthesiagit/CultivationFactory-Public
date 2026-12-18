"""Who runs a creature at the table: the match's recorded control modes.

Moved unchanged from combat/ext/__init__.py (the deleted hook framework).
"ai_controlled" reads only saved match facts on the engine, so this module
imports nothing and any module may import it without a cycle.
"""
from __future__ import annotations

from typing import Any


def ai_controlled(engine: Any, actor: Any) -> bool:
    """Whether ``actor`` is run by a computer instead of a person at the table.

    Who controls a creature is a saved fact about the match, not a guess: the table records each
    participant's control mode when the match is created (``gate5_service``'s
    ``participant_control_modes``) and the engine keeps it on ``typed_control_modes``. A
    LOCAL_AUTO/API_AUTO participant has nobody to press a button, so a plug-in that must ask that
    creature a question decides for it; a MANUAL/SUGGESTED/MANUAL_AI_BRIDGE participant is the
    table's to answer, and the service asks them (see ``gate5_service.answer_pending_choice``).

    A creature is looked up by its controlling participant -- the table drives summons, companions
    and other dependents through the character that owns them -- and a match with no recorded mode
    for it is read as MANUAL, the same default gate2_engine and gate5_service use.

    For a Needle choice, pass this as ``ask(..., automatic=...)``: ``automatic=True`` lets the
    controller take the preferred option (``gate4_controller.choose_reaction`` reads
    ``automatic_use or not allow_decline``), ``automatic=False`` leaves the question to the person
    at the table. Team membership is not a control mode -- allies are not automatic, and an
    enemy is not the reason a creature's own choice is made for it. Used by d20_floor's replacement
    and keep-cost questions, life_state's soul-return and continuity prompts, and any other plug-in
    whose "may" or "choose" text has to be decided for a computer-run creature.
    """
    modes = getattr(engine, "typed_control_modes", None)
    if modes is None:
        modes = (getattr(engine, "_roster_setup", {}) or {}).get("participant_control_modes", {}) or {}
    if actor is None or not modes:
        return False
    for key in (getattr(actor, "owner_id", None), getattr(actor, "entity_id", None)):
        if key and modes.get(key) in {"LOCAL_AUTO", "API_AUTO"}:
            return True
    return False
