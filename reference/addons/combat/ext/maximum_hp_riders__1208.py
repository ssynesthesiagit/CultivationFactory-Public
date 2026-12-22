"""The shared keyed maximum-Hit-Point reduction.

``max_hp_loss(engine, target, amount, source, name=..., key=...)`` is the shared
"reduce a creature's current and maximum Hit Points by N until you finish a Long
Rest" step. A fight contains no rest (combat/ext/d20_rewrite.py: "once per long rest
or scene" is once per fight), so the reduction is keyed on its own condition and
lasts the rest of the fight; the printed Long Rest is what ends it between fights.

The old Iron-Bone Stew / Modify Characteristics add-on is kept read-only in
reference/addons/combat/ext/maximum_hp_riders.py (STRIPALL 2026-12-07).
"""
from .. import maximum_hp
import re

LOST = 'condition:typed.maximum_hp_lost'


def max_hp_loss(engine, target, amount, source, *, name='', key='', label=''):
    """Reduce current and maximum Hit Points by ``amount`` under a keyed condition; returns the max-HP delta.

    ``amount`` is this payment; the keyed condition carries the total paid so far, so paying twice takes 20 off the
    maximum (not 10 twice over) and takes 20 off current Hit Points (not 10, then 10 again from an unchanged total). One
    key therefore stacks into one reduction. A living target never drops to 0 by this: the printed reduction is a lasting
    wound, and combat/maximum_hp.py never revives anyone at 0. ``key`` must be stable across processes (it becomes part of
    the saved condition id). Only the new payment reaches current Hit Points; removing the condition restores the maximum
    it reduced and heals nothing, so the earlier payments are not charged twice. A condition saved before the running
    total was added (2026-10-05) keeps its earlier payments too: its stored ``amount`` is read as the total paid. The
    returned delta is this payment's own
    share of the loss (``-amount``), which is what the caller logs; the 1-HP floor in combat/maximum_hp.py can leave the
    maximum higher than that on a creature that is already at it.
    """
    amount = int(amount or 0)
    if amount <= 0 or target is None or not target.active or target.current_hp <= 0:
        return 0
    text = label or f'{name or "This"}: {amount} fewer maximum Hit Points until you finish a Long Rest'
    slug = re.sub(r'[^a-z0-9]+', '_', f'{key or source}:{text}'.lower()).strip('_')[:48]
    condition_id = f'{LOST}.{slug}'
    held = next((c for c in target.conditions.values() if c.condition_id == condition_id), None)
    prior = dict((held.data if held is not None else None) or {})
    # A fight saved before the running total existed (2026-10-05) holds `amount` = everything paid so far and no `lost`,
    # with that total already sitting in the creature's maximum-HP adjustment. Read that as the amount paid so far, so
    # the next payment stacks onto it instead of dropping the earlier ones and restoring their reduction.
    paid = int(prior['lost'] if 'lost' in prior else (prior.get('amount') or 0))
    total = paid + amount
    engine._remove_condition(target, condition_id, source)
    engine._apply_condition(target, condition_id, source, target.entity_id, expires_on='UNTIL_REMOVED',
                            data={'label': text, 'amount': amount, 'lost': total})
    condition = next(c for c in reversed(list(target.conditions.values())) if c.condition_id == condition_id)
    maximum_hp.bind(engine, target, condition, -total, label=text, current_delta=-amount, current_floor=1)
    return -(total - paid)
