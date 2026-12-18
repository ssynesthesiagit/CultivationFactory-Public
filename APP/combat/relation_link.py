"""A named link between two creatures (ENGPREP1 form N2), recorded as a condition on each partner.

  relation_link  {"name": "lightning_link", "partners": "actor_target" | "two_targets",
                  "duration": <expiry word or counted duration>, "payload": {"proposition": "Strike the Fool"}}

The printed rows this form exists for ("both targets are linked until the start of your next turn",
two chosen creatures bound together, a chosen Foil with a Proposition) are partner-to-partner facts,
not side/allegiance changes, so they do not belong in combat/relations.py (ALLY/ENEMY pairs): putting
them there would corrupt ally/enemy routing. Each partner instead holds a
``condition:typed.relation_link.<slug(name)>`` condition whose data names the other partner
(``partner_id``), the link (``link``) and a plain-words ``label``, plus the row's ``payload``
fields as written. Expiry, persistence and replay come free from the condition system;
the duration resolves through ``effect_expiry`` like every other effect row, never fight-long by
accident.

Read by combat/effect_kinds.py (the EFFECTS registry, kind ``relation_link``). Consumers in later
lanes (damage transfer, teleport-to-partner, opportunity-attack exceptions) read the durable record
through ``linked``/``partner`` below; this module supplies only the record. Partners are creatures
only in v1: links to objects or places need object ids as partner keys (a later form).
"""
from typing import Any

PREFIX = "condition:typed.relation_link."


def _records(actor: Any, name: str | None) -> list[Any]:
    """This creature's link records, optionally only those of the named link."""
    if name is not None:
        from .typed_executor import slug

        wanted = slug(name)
        return [c for c in actor.conditions.values()
                if c.condition_id.startswith(PREFIX)
                and slug(c.data["link"]) == wanted]
    return [c for c in actor.conditions.values() if c.condition_id.startswith(PREFIX)]


def linked(engine: Any, a: Any, b: Any, name: str | None = None) -> bool:
    """Are ``a`` and ``b`` linked as ``name`` (any link when ``name`` is None)?

    Both partners must hold the reciprocal record naming the other, so a link one side has
    already lost to expiry no longer counts.
    """
    a_id, b_id = a.entity_id, b.entity_id
    if a_id == b_id:
        return False
    left, right = engine.state.actors.get(a_id), engine.state.actors.get(b_id)
    if left is None or right is None:
        return False
    return (
        any(c.data["partner_id"] == b_id for c in _records(left, name))
        and any(c.data["partner_id"] == a_id for c in _records(right, name))
    )


def partner(engine: Any, actor: Any, name: str | None = None) -> Any | None:
    """The creature ``actor`` is linked to as ``name`` (any link when ``name`` is None), or None."""
    holder = engine.state.actors.get(actor.entity_id)
    if holder is None:
        return None
    for record in _records(holder, name):
        other = engine.state.actors.get(record.data["partner_id"])
        if other is not None and linked(engine, holder, other, name):
            return other
    return None


def apply(ctx: Any, row: dict[str, Any]) -> None:
    """Link the row's pair of creatures: the user and its first target (``actor_target``, the
    measured default shape), or its first two targets (``two_targets``)."""
    from .typed_executor import effect_expiry, slug

    if row["partners"] == "two_targets":
        pair = ctx.targets[:2]
    else:
        pair = [ctx.actor, ctx.targets[0]] if ctx.targets else []
    if len(pair) < 2 or pair[0].entity_id == pair[1].entity_id:
        return
    name = row["name"]
    words = name.replace("_", " ").title()
    for holder, other in ((pair[0], pair[1]), (pair[1], pair[0])):
        ctx.engine._apply_condition(
            holder, PREFIX + slug(name), ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, holder, condition=True),
            data={**row.get("payload", {}), "partner_id": other.entity_id, "link": name,
                  "label": str(row.get("label") or f"{words}: linked to {other.display_name}")})
