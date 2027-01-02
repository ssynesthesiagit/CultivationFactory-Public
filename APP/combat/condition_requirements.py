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
* plug-ins that ask the engine the same question.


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

    A "condition:" requirement must match the carried id exactly; "condition:typed.state.a|b" is
    met by either state. Any other requirement is a plain name and matches the name segment of a
    carried id.
    """
    required = str(requirement or "")
    if not required:
        return False
    if required.startswith("condition:"):
        scope, _, names = required.rpartition(".")
        wanted = {f"{scope}.{name}" for name in names.split("|")}
        return any(condition.condition_id in wanted for condition in actor.conditions.values())
    return any(condition_name(condition.condition_id) == required
               for condition in actor.conditions.values())


from typing import Any
from .target_knowledge import can_see
from .typed_executor import condition_rule_instances, condition_rules, formula_value


def source_visible(engine: Any, actor: Any, source_id: str | None) -> bool:
    """Whether the condition bearer can currently see its recorded source."""
    source = engine.state.actors.get(source_id)
    if source is not None:
        return can_see(engine, actor, source)
    from .senses import perceives_cell

    zone = engine.state.zones.get(source_id)
    return zone is not None and perceives_cell(engine, actor, zone.center)


def condition_defenses(engine, target, damage_type, typed, source_actor_id):
    """Resistance rows a condition on the target grants against one damage type.

    Two printed shapes carry them, both read here so every damage reader
    (``typed_reactions._defenses``/``additional_defenses`` and the Defences
    card) sees the same rows: a rule's flat ``damage_resistances`` list, and
    typed ``damage_resistance_rules`` rows (kind, damage types or an
    ``except_damage_types`` list, and gates such as ``mundane_only`` that
    ``_defense_applies`` still judges against the packet). One With The Night
    and Ash Form carry the second shape in their condition data.
    """
    from .needle import numbers_of

    rows = []
    kind = str(damage_type).upper()
    for condition, rule in condition_rule_instances(target):
        kinds = [str(item).upper() for item in rule.get('damage_resistances') or ()]
        if 'ALL' in kinds or kind in kinds or source_actor_id and rule.get('resist_from') == source_actor_id:
            rows.append({'kind': 'resistance', 'damage_types': [kind]})
        for defense in rule.get('damage_resistance_rules') or []:
            if kind in [str(item).upper() for item in defense.get('except_damage_types') or ()]:
                continue
            named = defense.get('damage_types')
            if named is not None and kind not in [str(item).upper() for item in named]:
                continue
            row = {'feature_id': (condition.data or {}).get('name') or condition.condition_id, **defense,
                   'kind': defense.get('kind') or 'resistance', 'damage_types': [kind]}
            if isinstance(row.get('amount'), str):  # "reduce it by PB": of whoever grants it
                row['amount'] = formula_value(row['amount'], numbers_of(engine, engine.state.actors[condition.source_actor_id]))[0]
            if defense.get('per_mark'):  # so much for each of the mark that carries it
                row['amount'] *= condition.data['count']
            rows.append(row)
    shooter = engine.state.actors.get(source_actor_id)
    if shooter is not None and shooter is not target and _ranged(typed):
        from .attack_modes import crossed_areas

        for zone, rule in crossed_areas(engine, shooter, target):  # "Resistance to Fire damage against ranged attacks passing through"
            if kind in (rule.get('resist') or ()) or (kind in rule.get('allies_resist', ())
                    and engine.state.actors[zone.owner_id].team_id == target.team_id):
                rows.append({'feature_id': zone.trigger_profile.get('name') or zone.zone_id, 'kind': 'resistance', 'damage_types': [kind]})
    return rows


def _ranged(typed):
    from .attack_delivery import is_ranged
    from .typed_reactions import _source_attack_kinds

    return any(is_ranged(kind, typed.get('range_ft'), typed.get('weapon')) for kind in _source_attack_kinds(typed))


def critical_condition(engine, attacker, target, spec, roll, intent):
    rules = condition_rules(target)
    distances = [rule.get('critical_hit_within_ft') for rule in rules]
    return any(rule.get('laid_open') for rule in rules) or roll.mode == "DISADVANTAGE" and any(
               rule.get('critical_with_disadvantage') for rule in condition_rules(attacker)) or any(type(distance) is int and distance >= 0 and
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


def roll_rules(engine, actor):
    """Pure eligibility; event delivery records forfeiture.

    with_sources returns eligible (condition, row) pairs for roll receipts and
    standing displays. Both forms apply the same Dodge eligibility filter.
    """
    from .typed_executor import condition_rule_instances
    instances = condition_rule_instances(actor, engine=engine)
    rows = [row for _, row in instances]
    if any(row.get('disabled_if_incapacitated_or_speed_zero') for row in rows):
        if engine._effective_speed(actor) <= 0 or any(row.get('no_actions') for row in rows):
            return [(condition, row) for condition, row in instances if not row.get('disabled_if_incapacitated_or_speed_zero')]
    return instances


"""Shared cleanup for conditions that make their bearer Incapacitated.

Data-defined persistent_companions remain when their parent condition ends.
The 2024 condition rules end Concentration when Incapacitated is imposed,
including through Stunned, Paralyzed, Petrified, or Unconscious. This lifecycle
hook uses Gate 2's evented ending path for current and held techniques.
"""


from typing import Any


def impose_persistent_companions(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Impose independent conditions on application and legacy-save removal.

    Nested delivery includes healing/condition-removal inside another event
    consumer. No configured companion, or an already present one, is inert.
    """
    if event_type not in {"CONDITION_APPLIED", "CONDITION_REMOVED"}:
        return
    payload = kwargs.get("payload") or {}
    if payload.get("retained_instance_update"):
        return
    from .typed_executor import CONDITION_PREFIX, rules

    name = str(payload.get("condition_id") or "")
    name = name[len(CONDITION_PREFIX):] if name.startswith(CONDITION_PREFIX) else ""
    name = (rules().get("condition_aliases") or {}).get(name, name)
    definition = rules()["conditions"].get(name, {})
    # Some imposed conditions remain after their parent ends (2024 Unconscious
    # leaves the creature Prone). These use ordinary persisted condition events,
    # not a temporary rule overlay or a parent-coupled expiry. The removal edge
    # also covers pre-fix saves which never stored the companion on application.
    for target_id in kwargs.get("target_ids") or ():
        actor = engine.state.actors.get(target_id)
        if actor is None:
            continue
        for companion in definition.get("persistent_companions") or ():
            cid = CONDITION_PREFIX + companion
            if any(c.condition_id == cid for c in actor.conditions.values()):
                continue
            engine._apply_condition(actor, cid, kwargs.get("source_definition_id") or "system:condition",
                                    kwargs.get("actor_id") or actor.entity_id,
                                    expires_on="STAND_UP" if rules()["conditions"].get(companion, {}).get("ends_on_stand_up") else "UNTIL_REMOVED")
def end_concentration_on_incapacitation(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Notify consumers, then end all current and held Concentration on new incapacity."""
    if event_type != "CONDITION_APPLIED":
        return
    payload = kwargs.get("payload") or {}
    if payload.get("retained_instance_update"):
        return
    from .needle import incapacitated  # the shared test gate4_engine's ends-if-incapacitated uses: Incapacitated or any state including it

    for target_id in kwargs.get("target_ids") or ():
        actor = engine.state.actors.get(target_id)
        if actor is None or not incapacitated(actor):
            continue
        from .posture import release_holds_on_incapacity

        release_holds_on_incapacity(engine, actor, kwargs)
        # Ending the current copy resumes the newest held copy. Keep using the
        # engine path until that resume chain is exhausted.
        while (newest := actor.concentration) is not None:
            engine._end_concentration(actor, "INCAPACITATED")
            if actor.concentration is newest:  # nothing can break this one
                break
        from . import concentration

        concentration.end_all_held(engine, actor, "INCAPACITATED")


"""Shared exact-instance cleanup for next-damage, next-attack and Overstrain riders.

These consumers refresh only their caster's conditions. Consumption removes the
selected instance, preserving independent instances belonging to other casters.
Events use the engine's ordinary CONDITION_REMOVED payload for replay.
"""
from typing import Any


def remove_instance(engine: Any, target: Any, instance_id: str, source: str) -> None:
    engine._remove_condition_instance(target, instance_id, source)


def refresh_owned(engine: Any, target: Any, name: str, owner_id: str, source: str) -> None:
    for iid, held in list(target.conditions.items()):
        if held.condition_id == name and held.source_actor_id == owner_id:
            remove_instance(engine, target, iid, source)
