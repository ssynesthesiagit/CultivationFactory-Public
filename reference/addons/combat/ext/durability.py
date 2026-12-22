"""Shared creation-time durability query for typed walls and bound objects.

Bonuses are frozen into the evented HP at creation; previews, damage, reload and
repairs do not reapply them. Default inert, strict nonnegative integer replies.
"""
def creation_bonus(ctx, kind):
    return 0
