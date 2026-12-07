"""Post-result numerical roll adjustments for native and typed attacks/saves.

Used by the native resolver and typed saves. No engine rule adjusts a settled
attack or save roll (confirmed_attack_roll_bonus, settled_save_roll_bonus), so
the effective roll is the rolled one.
"""
def apply_bonus(engine, roll, source_id, hook_name, *args):
    return roll
