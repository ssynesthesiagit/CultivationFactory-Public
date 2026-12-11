"""One answer to "does this creature carry the condition an action names?".

An action may declare the state it requires either as a full instance id
("condition:core.grappled") or as the condition's plain printed name ("prone",
"grappled", "restrained"). A plain name is needed because the *same* stance is
carried under different ids depending on which runtime applied it
(condition:typed.prone, condition:core.prone), so an ability that prints a
requirement cannot pin one runtime's id.

The name is the condition's own name segment, the one the pill and the fight log
show ("condition:typed.state.calamity_briar_incarnation" -> "calamity_briar_incarnation"),
never a scope or namespace word: a plain name therefore cannot match every
"state." condition by accident.

Used by:
* ``gate2_engine.Gate2Engine._has_condition`` -- legality, the table's refusal
  sentence and the sheet's greyed row;
* ``ai_tactics._own_prerequisites`` -- the planner's "is this action ready?" fact,
  so the planner cannot disagree with the engine about a declared requirement;
* plug-ins that ask the engine the same question (``combat/ext/charge_marks.py``,
  ``combat/ext/ancestral_channeler.py``).

Read-only: it inspects the actor's own conditions and changes nothing.
"""

from __future__ import annotations

from .condition_names import condition_key


def condition_name(condition_id: object) -> str:
    """The name segment of a condition id: "condition:typed.state.foo" -> "foo"."""
    key = condition_key(condition_id)
    return key.rsplit(".", 1)[-1] if key else ""


def condition_present(actor: object, requirement: object) -> bool:
    """True when ``actor`` carries the condition named by ``requirement``.

    A "condition:" requirement must match the carried id exactly, as it always
    has. Any other requirement is a plain name and matches the name segment of a
    carried id.
    """
    required = str(requirement or "")
    if not required:
        return False
    if required.startswith("condition:"):
        return any(condition.condition_id == required for condition in actor.conditions.values())
    return any(condition_name(condition.condition_id) == required
               for condition in actor.conditions.values())


from typing import Any
from .target_knowledge import can_see
from .typed_executor import condition_rules


def source_visible(engine: Any, actor: Any, source_id: str | None) -> bool:
    """Whether the condition bearer can currently see its recorded source."""
    source = engine.state.actors.get(source_id)
    return source is not None and can_see(engine, actor, source)


def condition_defenses(engine, target, damage_type, typed, source_actor_id):
    rows = []
    for rule in condition_rules(target):
        kinds = [str(kind).upper() for kind in rule.get('damage_resistances') or ()]
        if 'ALL' in kinds or damage_type in kinds:
            rows.append({'kind': 'resistance', 'damage_types': [damage_type]})
    return rows


def critical_condition(engine, attacker, target, spec, roll, intent):
    distances = [rule.get('critical_hit_within_ft') for rule in condition_rules(target)]
    return any(type(distance) is int and distance >= 0 and
               engine._distance_actor_to_actor(attacker, target) <= distance for distance in distances)


def lost_benefits(engine, event):
    """Permanently forfeit flagged conditions after evented incapacitation/Speed 0."""
    for actor in engine.state.actors.values():
        rules = condition_rules(actor)
        if not any(row.get('disabled_if_incapacitated_or_speed_zero') for row in rules):
            continue
        if engine._effective_speed(actor) > 0 and not any(row.get('no_actions') for row in rules):
            continue
        from .typed_executor import CONDITION_PREFIX, rules as rule_table
        for condition in list(actor.conditions.values()):
            name = (rule_table().get('condition_id_aliases') or {}).get(condition.condition_id, condition.condition_id.removeprefix(CONDITION_PREFIX))
            name = (rule_table().get('condition_aliases') or {}).get(name, name)
            row = {**rule_table()['conditions'].get(name, {}), **((condition.data or {}).get('rule') or {})}
            if row.get('disabled_if_incapacitated_or_speed_zero'):
                engine._remove_condition(actor, condition.condition_id, condition.source_definition_id)


def roll_rules(engine, actor, *, with_sources=False):
    """Pure eligibility; event delivery records forfeiture.

    with_sources returns eligible (condition, row) pairs for roll receipts and
    standing displays. Both forms apply the same Dodge eligibility filter.
    """
    from .typed_executor import condition_rule_instances
    instances = condition_rule_instances(actor, engine=engine) if with_sources else None
    rows = [row for _, row in instances] if with_sources else condition_rules(actor, engine=engine)
    if any(row.get('disabled_if_incapacitated_or_speed_zero') for row in rows):
        if engine._effective_speed(actor) <= 0 or any(row.get('no_actions') for row in rows):
            if with_sources:
                return [(condition, row) for condition, row in instances if not row.get('disabled_if_incapacitated_or_speed_zero')]
            return [row for row in rows if not row.get('disabled_if_incapacitated_or_speed_zero')]
    return instances if with_sources else rows
