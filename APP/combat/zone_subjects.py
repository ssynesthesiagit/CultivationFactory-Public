"""Pure additional eligibility for zone rules, triggers and terrain."""


def allowed(engine, zone, actor, spec):
    from .ext.creature_kinds import zone_kinds
    from .ext.field_rules import terrain_triggers
    from .ext.physiology import physiology_zone_recipient_allowed
    replies = (zone_kinds(engine, zone, actor, spec), terrain_triggers(engine, zone, actor, spec),
               physiology_zone_recipient_allowed(engine, zone, actor, spec))
    for reply in replies:
        if reply is None:
            continue
        if type(reply) is not bool:
            raise ValueError('zone_recipient_allowed must return None or a boolean')
        if not reply:
            return False
    return True
