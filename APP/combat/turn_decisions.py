"""Shared read-only turn scheduling for Gate2Engine and CombatService.

All creatures retain their initiative slots for expiry. Stamped new fights omit
defeated/dead turns; historical fights retain their old boundaries. Dying and
Stable creatures keep actual turns for death saves and recovery. After those turn-start effects they have no decision
unless they recovered or still have a legal option besides End Turn. A save
or a defeat during the current turn can also leave one forced End Turn to commit;
the service completes it locally without changing
the participant's chosen control mode. Setup and pending resolutions always keep
their own decision authority. Conscious creatures at zero HP can still act.
"""


FINALIZED_TURNS = "skip_finalized_v1"


def omits_turn(engine, actor_id):
    """New-fight scheduler query, before turn callbacks; HP alone never omits a turn.

    Keep records/initiative slots and all legacy saves. Waiting/destroyed summon
    bodies are inactive; present summons still use their own command lifecycle.
    Dying/Stable creatures keep saves/recovery, including owned recovery rules.
    """
    if engine.state.rules.get("finalized_turns") != FINALIZED_TURNS:
        return False
    actor = engine.state.actors[actor_id]
    from .life_state import is_deceased
    return is_deceased(actor) or (not actor.active and actor.life_state not in ("DYING", "STABLE"))


def passes_without_decision(engine, actor_id):
    """Whether this current turn has only its automatic End Turn remaining.

    Pure query: no state changes, events, controller calls or ability-specific
    rules. Call after turn-start gameplay so a successful recovery keeps its turn.
    """
    state = engine.state
    if (state.terminal_result is not None or state.setup_tasks
            or state.pending_resolution is not None or actor_id != state.current_actor_id):
        return False
    actor = state.actors[actor_id]
    if not actor.active:
        return True
    from .beats import EMPTY
    if actor.life_state not in ("DYING", "STABLE") and not actor.turn_flags.get(EMPTY):
        return False
    # A downed fighter whose only legal option is End Turn (dying, stable,
    # restrained, no action), or one whose turn is empty, passes on its own under every controller. Any real
    # option in the legal candidates keeps the normal control decision.
    return all(c.kind == "END_TURN" for c in engine.legal_candidates())
