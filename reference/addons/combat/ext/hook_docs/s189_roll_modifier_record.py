"""Roll-modifier record (combat/ext/roll_modifiers.py).

Name
    roll_modifier -- one typed effect row, read by roll_modifiers().

Arguments (effect row)
    roll: "attack" | "damage" | "save" | "check" (required).
    amount: a signed number, "pb", "half_pb" or a dice string such as "-1d4" (optional).
    mode: "ADVANTAGE" | "DISADVANTAGE" (optional; at least one of amount/mode is required).
    consume: "next" (default) | "held" | "until_expiry".
    scope: {"source": id or [ids], "target": id or [ids], "against": [save category], "damage_types": [type]}
        -- every key optional; a source/target id matches exactly or as a family prefix.
    against / damage_types: the same filters at row level (the existing keys).
    once_per_turn: a key; the record contributes at most once per creature turn.
    applies_to, duration, expires, evidence: the ordinary effect keys.

Return
    roll_modifiers(engine, creature, roll, source=None, *, target=None, against=None, damage_type=None)
    returns [{"amount": int, "mode": str | None, "source_id": str | None}], the applicable
    records for that roll. A "next" record is removed from the creature as it is read; "held"
    and "until_expiry" remain.

Default-inert behaviour
    A creature with no roll_modifier condition gets an empty list. The condition carries the
    printed deadline through effect_expiry, so it ends with its state (a held record stops when
    its condition is removed) and reloads from saved plain data. Callers are the attack d20
    checkpoint and damage assembly (combat/typed_executor.py) and block_save.
"""
