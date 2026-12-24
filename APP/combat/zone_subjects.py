"""Pure additional eligibility for zone rules, triggers and terrain."""


def allowed(engine, zone, actor, spec):
    from .creature_types import zone_kinds
    from .summons import of_group
    from .zones import terrain_triggers
    from .physiology import physiology_zone_recipient_allowed

    if spec.get("exclude_owner") and actor.entity_id == zone.owner_id:  # "a chosen ally", never the user
        return False
    if spec.get("while") or spec.get("unless"):  # a part of the area that works only while its owner is (not) in that state
        from .event_filters import _in_state

        owner = engine.state.actors.get(zone.owner_id)
        if owner is None or spec.get("while") and not _in_state(engine, owner, owner, spec["while"]) or (
                spec.get("unless") and _in_state(engine, owner, owner, spec["unless"])):
            return False
    if spec.get("subject"):  # only a creature in this state, as the owner sees it
        from .event_filters import _in_state

        if not _in_state(engine, engine.state.actors[zone.owner_id], actor, spec["subject"]):
            return False
    group = spec.get("own_summon")  # only the area owner's own creatures of this group
    replies = (not group or of_group(engine, engine.state.actors[zone.owner_id], actor, group), zone_kinds(engine, zone, actor, spec), terrain_triggers(engine, zone, actor, spec),
               physiology_zone_recipient_allowed(engine, zone, actor, spec))
    for reply in replies:
        if reply is None:
            continue
        if type(reply) is not bool:
            raise ValueError('zone_recipient_allowed must return None or a boolean')
        if not reply:
            return False
    return True
