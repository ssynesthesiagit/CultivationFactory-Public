"""PATHSPIRIT1F1 dice-delivery seam (combat/typed_executor.py block_dice_delivery).

Name: block_dice_delivery(ctx, effect) -> None, reached only for a custom typed
row whose ``type`` is in neither BLOCKS nor combat/effect_kinds.EFFECTS (the
zone fallback in block_zone reaches it too when no zone_spec was compiled).

Arguments: ``ctx`` is the ordinary typed-activation Context; ``effect`` is the
typed row as data. The row may carry ``dice_delivery`` naming one of
"damage", "healing" or "temp_hp", plus ``dice``/``dice_by_cl``,
``damage_types``, ``formula``, ``flat`` and its declared ``applies_to``.

Behaviour: the row's evidence is emitted as a GM rider first (clauses the dice
do not cover stay visible), then the dice are rolled and dealt by the existing
block for that delivery (block_damage / block_healing / block_temp_hp) with
the row's own subjects. Return is always None.

Default-inert: a row without ``dice_delivery``, with an unrecognised value, or
with no dice rolls nothing and stays a rider, exactly as before this seam. Only
rows whose printed dice are dealt at the moment the row itself resolves name
the field; dice belonging to a later sub-action (an asset's strike, a zone
pulse, an on-hit or save-branch rider) do not name it and roll nothing early.
"""
