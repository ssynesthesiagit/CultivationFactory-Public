"""Which augments the next use of an ability carries.

Every combination of an ability's augments is compiled once (combat/factory_compiler.py _augment_combinations). A
fighter's choice is a condition that stays until changed (a free toggle per augment); a fight then offers only the
chosen combination, so choosing among many augments does not multiply the squares an area ability can be aimed at. A
fighter that has not chosen -- the AI, or a player who never opens the panel -- is offered the ability and each single
augment, as before.
"""

from __future__ import annotations

from typing import Any

from .catalog_queries import catalog_fact

AUGMENTS = "condition:typed.augments"


def families(engine: Any) -> dict[str, list[tuple[str, dict[str, Any]]]]:
    """{owner id: [(ability id, its augment loadout)]}, read once from the action catalog."""
    cached = engine.__dict__.get("_augment_families")
    if cached is None:
        cached = {}
        for action in engine.action_catalog.values():
            loadout = (action.parameters or {}).get("augment_loadout")
            if loadout:
                cached.setdefault(action.owner_id, []).append((action.source_definition_id, loadout))
        engine.__dict__["_augment_families"] = cached
    return cached


def chosen(actor: Any, family: str) -> list[str] | None:
    for condition in actor.conditions.values():
        if condition.condition_id == AUGMENTS and (condition.data or {}).get("family") == family:
            return list((condition.data or {}).get("augments") or [])
    return None


def in_use(engine: Any, actor: Any, family: str, loadout: dict[str, Any]) -> list[str] | None:
    """The chosen augments that go together now: of a pair only a state joined, the first alone once that state has ended."""
    picked = chosen(actor, family)
    for _one, other in _clashes(loadout, picked or []):
        if not _joined(engine, actor, loadout, other):
            picked.remove(other)
    return picked


def active_action(family: str, loadout: dict[str, Any], picked: list[str] | None) -> str | None:
    """The action a use of the ability runs with the chosen augments (None: not chosen)."""
    if picked is None:
        return None
    return loadout["combos"].get("|".join(sorted(picked)), family) if picked else family


def button_action_sources(engine: Any, actor: Any) -> dict[str, str]:
    """Map family buttons to their chosen action, for table aliases and explanations.

    Unmapped buttons stand for their own source, including unselected versions.
    """
    selected = {}
    for family, config in families(engine).get(actor.entity_id, []):
        source = active_action(family, config, in_use(engine, actor, family, config))
        if source is not None and source != family:
            selected[family] = source
    return selected


def hidden(engine: Any, actor: Any) -> set[str]:
    """The augmented versions of its abilities it is not offered now."""
    out: set[str] = set()
    for family, loadout in families(engine).get(actor.entity_id, []):
        combos = loadout.get("combos") or {}
        every = {family, *combos.values()}
        picked = in_use(engine, actor, family, loadout)
        if picked is None:
            allowed = {family, *(combos[row["key"]] for row in loadout.get("augments") or [] if row["key"] in combos)}
        else:
            allowed = {active_action(family, loadout, picked)}
        out |= every - allowed
    # General targeting variants share their original action's availability.
    # They cannot bypass a chosen augment loadout or create duplicate families.
    out |= {variant for variant, original in catalog_fact(engine, 'targeting_variants', _variants).get(actor.entity_id, ())
            if original in out}
    return out


def _variants(catalog: dict[str, Any]) -> dict[str, list[tuple[str, str]]]:
    """{owner id: [(targeting variant's ability id, id of the ability it is a variant of)]}."""
    owners: dict[str, list[tuple[str, str]]] = {}
    for action in catalog.values():
        if original := (action.parameters or {}).get('targeting_variant_of'):
            owners.setdefault(action.owner_id, []).append((action.source_definition_id, original))
    return owners


def _augment_row(loadout: dict[str, Any], key: str) -> dict[str, Any]:
    return next((row for row in loadout.get("augments") or [] if row.get("key") == key), {})


def _excludes(loadout: dict[str, Any], key: str) -> set[str]:
    return set(_augment_row(loadout, key).get("excludes") or ())


def _clashes(loadout: dict[str, Any], picked: list[str]) -> list[tuple[str, str]]:
    return [(one, other) for number, one in enumerate(picked) for other in picked[number + 1:]
            if other in _excludes(loadout, one) or one in _excludes(loadout, other)]


def _joined(engine: Any, actor: Any, loadout: dict[str, Any], key: str) -> bool:
    """Whether the actor is in the state that lets this augment share a use with one it excludes (``paired_while``)."""
    from .event_filters import _holds_state

    state = _augment_row(loadout, key).get("paired_while")
    return bool(state) and _holds_state(engine, actor, state)


def _needed(loadout: dict[str, Any], key: str, picked: list[str]) -> bool:
    """Whether what this augment adds to ("+2 CP on Deepen the Calamity") is chosen, if it adds to one."""
    needs = _augment_row(loadout, key).get("needs")
    return not needs or bool(set(needs) & set(picked))


def toggle(engine: Any, actor: Any, family: str, augment: str | None, source: str) -> None:
    """Turn one augment on or off for the ability's next uses (None clears them all).

    A reviewed modifier's ``excludes`` relation is a printed incompatibility, not a UI preference
    (Eternal Darkness cannot centre on a creature, so it cannot carry Clinging Darkness). Refuse the
    whole toggle with that printed sentence before changing the stored choice; compilation has already
    omitted the illegal combination, so this only explains why the option is unavailable.
    """
    loadout = next((row for fam, row in families(engine).get(actor.entity_id, []) if fam == family), None)
    if loadout is None:
        return
    picked = chosen(actor, family) or []
    if augment is None:
        picked = []
    elif augment in picked:
        picked = [key for key in picked if key != augment]
        picked = [key for key in picked if _needed(loadout, key, picked)]
    else:
        conflict = next((key for key in picked
                         if key in _excludes(loadout, augment) or augment in _excludes(loadout, key)), None)
        if conflict is not None and not (len(_clashes(loadout, [*picked, augment])) == 1
                                         and (_augment_row(loadout, augment).get("paired_joined") or _joined(engine, actor, loadout, augment))):
            reason = (_augment_row(loadout, augment).get("exclude_reason")
                      or _augment_row(loadout, conflict).get("exclude_reason")
                      or "These ability improvements cannot be combined.")
            raise ValueError(reason)
        if not _needed(loadout, augment, picked):
            raise ValueError(f"{_augment_row(loadout, augment)['name']} adds to another improvement: choose that one first.")
        picked = [*picked, augment]
        if len(picked) > 1 and "|".join(sorted(picked)) not in loadout["combos"]:
            raise ValueError("No more of these ability improvements fit on one use.")
    names = {row["key"]: row["name"] for row in loadout.get("augments") or []}
    for iid, condition in list(actor.conditions.items()):
        if condition.condition_id == AUGMENTS and (condition.data or {}).get("family") == family:
            del actor.conditions[iid]
            engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid})
    family_name = getattr(engine.action_catalog.get(family), "display_name", family)
    engine._apply_condition(actor, AUGMENTS, source, actor.entity_id, expires_on="UNTIL_REMOVED",
                            data={"family": family, "family_name": family_name, "augments": picked,
                                  "label": " + ".join(names.get(key, key) for key in picked) or "no augments"})


# ---- folded from combat/ext/paid_hit.py ----
from typing import Any

from .display_text import one_paragraph, plain
from .needle import ask, checkpoint_id


def rule_text(source: str) -> str:
    """The printed rule of one ability, or of each talent joined in a composed rider, as one paragraph."""
    from .observer_information import printed_text

    return one_paragraph("\n".join(plain(printed_text(part)).replace("\n- ", "\n").removeprefix("- ")
                                    for part in source.split("+")))


def apply_paid_effects(ctx: Any, target: Any, source: str, costs: list, effects: list) -> None:
    """Shared activation executor for paid_hit and attack_modifiers loadouts.

    Callers own choice, affordability and eligibility. One payment belongs to
    one confirmed hit. The child names the selected rider via effect_source;
    the triggering attack and parent context stay unchanged. Only named hit
    metadata survives between activations.
    """
    for resource, amount in costs:
        ctx.engine._spend_resource(ctx.actor, resource, amount, source)
    from .typed_executor import run_effects
    hit_cache = {key: value for key, value in ctx.damage_cache.items() if isinstance(key, str)}
    run_effects(ctx.on_hit_context(target, damage_cache=hit_cache, effect_source=source), effects)
    ctx.damage_cache.update({key: value for key, value in hit_cache.items() if isinstance(key, str)})


def effect_can_apply(ctx: Any, row: dict[str, Any]) -> bool:
    """Pure loadout eligibility before consent/payment, on the hit context.

    Ordinary mark wrappers read live owner marks, including Opened's existing
    pre-strike contract. Explicit hit-time gates read only the captured snapshot;
    capture still vetoes detaching those rows. Nested gates must expose at least
    one eligible effect. This query never executes effects or consumes a use.
    Deferred rows count: the executor registers their watches when they run, so
    excluding them here would drop a detached rider (and its payment) entirely.
    """
    from .effect_eligibility import eligible
    from .mark_limits import count as held_marks
    from .typed_executor import _effect_refused, bears_mark, mark_condition_id, opened_before

    if not eligible(ctx, row, include_deferred=True) or _effect_refused(ctx, row):
        return False
    if row.get("type") not in ("if_marked", "if_not_marked"):
        return True
    raw = row.get("mark")
    names = [str(name).strip() for name in (raw if isinstance(raw, list) else [raw]) if str(name or "").strip()]
    if not names:
        return False
    subject = ctx.actor if row.get("applies_to") == "self" else ctx.target
    if subject is None:
        return False
    def marked(name):
        if row.get("at") == "hit":
            return bool(ctx.damage_cache.get("_marks_at_hit", {}).get(subject.entity_id, {}).get(name))
        if row.get("least"):
            return held_marks(ctx.engine, ctx.actor, subject, name) >= row["least"]
        before = (opened_before(ctx.engine, ctx.actor.entity_id, subject.entity_id)
                  if mark_condition_id(name, ctx.actor.entity_id) == mark_condition_id("Opened", ctx.actor.entity_id) else None)
        return before if before is not None else bears_mark(subject, ctx.actor.entity_id, name)
    has_mark = any(marked(name) for name in names)
    if has_mark != (row["type"] == "if_marked"):
        return False
    from dataclasses import replace
    inner = replace(ctx, target=subject, targets=[subject])
    return any(effect_can_apply(inner, nested) for nested in row.get("effects") or [])


def paid_hit(ctx: Any, target: Any, kind: str, *, confirmed=False):
    if not confirmed and getattr(ctx, "attack_damage_context", None) is not None:
        target = ctx.engine.state.actors[ctx.attack_damage_context.target_id]
    if kind != "weapon" or not target.active:
        return
    owners = {row.get("feature_id") for row in
              (getattr(ctx.engine, "typed_passive_rows", {}) or {}).get(ctx.actor.entity_id, [])
              if row.get("block") == "paid_hit" and row.get("choice_owner")}
    if not owners:
        return
    from .roll_modifiers import is_roll_modifier, fold_confirmed_rows
    held = ctx.damage_cache.setdefault("_paid_hit_roll_choices", {})
    total = 0
    if not confirmed:
        for source, effects in list(held.items()):
            if effects:
                apply_paid_effects(ctx, target, source, [], effects)
            held[source] = []
    for choice in ctx.typed.get("paid_hit_choices") or []:
        if choice["id"] not in owners:
            continue
        if choice["id"] in held:
            continue
        if confirmed:
            if not any(is_roll_modifier(row) for option in choice["options"] for row in option["effects"]):
                continue
            held[choice["id"]] = []
        from .critical_attacks import automatic, chosen, family
        if not automatic(ctx.engine, ctx.actor) and chosen(ctx.actor, family(ctx), choice).get("family"):
            continue  # the persistent player row owns this decision now
        options = [option for option in choice["options"] if all(
            ctx.actor.resources.get(resource, 0) >= amount for resource, amount in option["costs"])]
        if not options:
            continue
        labels = {}
        for option in options:
            price = ", ".join(f"{amount} {resource.rsplit('.', 1)[-1].replace('_', ' ').title()}"
                              for resource, amount in option["costs"])
            labels[option["id"]] = f"{option['label']} (pay {price} for this hit)"
        picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "paid_hit", choice["id"], target.entity_id),
            ctx.actor, "choice:needle.paid_hit", list(labels), labels=labels, allow_decline=True,
            target_id=target.entity_id, name=choice["name"], feature_id=choice["id"],
            prompt=f"{choice['name']}: {ctx.action.display_name} hit {target.display_name}. "
                   f"{rule_text(choice['id'])} "
                   "Choose an effect and pay its listed cost for this hit, or decline to keep the ordinary hit. "
                   "You pay separately for each hit; conditions last for the duration shown in the option. "
                   "Later attacks continue normally.")
        selected = next((option for option in options if option["id"] in picked), None)
        if selected is None:
            continue
        if confirmed:
            total += fold_confirmed_rows(ctx, target, [row for row in selected["effects"] if is_roll_modifier(row)])
            for resource, amount in selected["costs"]:
                ctx.engine._spend_resource(ctx.actor, resource, amount, choice["id"])
            held[choice["id"]] = [row for row in selected["effects"] if not is_roll_modifier(row)]
        else:
            apply_paid_effects(ctx, target, choice["id"], selected["costs"], selected["effects"])
    return total


def confirmed_paid_roll(engine, attacker, target, spec, intent, source):
    """Unconfigured and automatic paid-hit menus retain one-roll delivery too."""
    frame = getattr(engine, "_typed_critical_scope", None)
    if not frame or frame[0].actor is not attacker or frame[0].source != source:
        return None
    ctx = frame[0]
    ctx.damage_cache["_paid_hit_roll_choices"] = {}
    kind = "weapon" if ctx.typed.get("weapon") is not None else "other"
    return paid_hit(ctx, target, kind, confirmed=True)


# ---- folded from combat/ext/thrown_equipment.py ----
import re
from types import SimpleNamespace

from .weapon_delivery import weapon_identity, is_weapon_hit
from . import carry



def copies(items):
    from factory_authoring.starting_kits import _authorities

    catalog = _authorities()[1]
    out, seen, changed = [], {}, False
    for item in items:
        source = item.get("item_id")
        properties = str(catalog.get(source, {}).get("properties") or "")
        if not re.search(r"\bThrown\b", properties, re.I):
            out.append(item)
            continue
        changed = True
        if item.get("combat_item_key"):
            out.append(item)
            number = 1 if item["combat_item_key"] == source else int(item["combat_item_key"].rsplit(".", 1)[-1])
            seen[source] = max(seen.get(source, 0), number)
            continue
        for _ in range(max(0, int(item.get("quantity", 1)))):
            seen[source] = seen.get(source, 0) + 1
            number = seen[source]
            # These are compile-time keys; the sheet and canonical kit stay intact.
            out.append({**item, "quantity": 1,
                        "combat_item_key": source if number == 1 else f"{source}.{number}",
                        "combat_weapon_key": "" if number == 1 else f"copy{number}",
                        **({"combat_name": f"{catalog[source]['name']} (copy {number})"} if number > 1 else {})})
    return out if changed else None


def traits(info):
    weapon = info["weapon"]
    if not re.search(r"\bThrown\b", str(weapon.get("properties") or ""), re.I):
        return None
    return {"thrown_equipment": {"returning_inscription": bool(info.get("returns"))}, "inventory_key": weapon.get("inventory_key")}


def equipment(ctx):
    """Return physical owner, base id, traits and possession condition, or None.

    A returning action keeps its launched copy across targets; a borrowed copy's
    condition remains on its physical owner. No additional weapon is invented.
    """
    base = weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None))
    action = ctx.engine.action_catalog.get(base)
    if action is None:
        return None
    contract = (action.parameters.get("typed") or {}).get("thrown_equipment")
    if contract is None:
        return None
    required = action.parameters.get("requires_held_weapon")
    if required:
        for owner in ctx.engine.state.actors.values():
            for iid, condition in owner.conditions.items():
                if condition.data.get("disables_action") == required and condition.data.get("held_by") == ctx.actor.entity_id:
                    return owner, required, contract, iid
        return None
    return ctx.actor, base, contract, None


def held(ctx, target, effect):
    if not is_weapon_hit(ctx, effect):
        return None
    action = ctx.engine.action_catalog.get(weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None)))
    if action is None or "thrown_equipment" not in (action.parameters.get("typed") or {}):
        return None
    item = equipment(ctx)
    if item is None:
        return False
    owner, base, _, held_instance = item
    if held_instance is None and any(c.data.get("disables_action") == base for c in owner.conditions.values()):
        return False
    return None


def offered(engine, actor, candidate, action):
    if action is None:
        return None
    typed = action.parameters.get("typed") or {}
    if not typed.get("weapon"):
        return None
    ctx = SimpleNamespace(engine=engine, actor=actor, action=action, typed=typed)
    for effect in typed.get("effects") or []:
        if effect.get("type") == "attack" and held(ctx, None, effect) is False:
            return False
    return None


def remove(ctx, owner, iid):
    condition = owner.conditions.pop(iid)
    ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id,
        target_ids=(owner.entity_id,), payload={"condition_id": condition.condition_id, "instance_id": iid})


def reweigh(ctx):
    for actor in ctx.engine.state.actors.values():
        carry.refresh(ctx.engine, actor, ctx.source)


def release_on_roll(engine, event_type, kwargs):
    if event_type != "ATTACK_ROLLED":
        return
    from .attack_provenance import current

    frame = current(engine)
    if frame is None or frame.get("thrown_released"):
        return
    if (kwargs.get("actor_id") != frame["actor_id"]
            or tuple(kwargs.get("target_ids") or ()) != (frame["target_id"],)
            or str((kwargs.get("payload") or {}).get("reason") or "").rsplit(":", 1)[0] != "ATTACK:" + frame["source"]):
        return
    ctx, effect = frame["context"], frame["effect"]
    if not is_weapon_hit(ctx, effect) or int(ctx.typed.get("range_ft") or 0) <= 5 or equipment(ctx) is None:
        return
    frame["thrown_released"] = True  # a reroll inside this scope never throws another copy
    release(ctx, engine.state.actors[frame["target_id"]], effect)


def release(ctx, target, effect):
    if not is_weapon_hit(ctx, effect) or int(ctx.typed.get("range_ft") or 0) <= 5:
        return
    item = equipment(ctx)
    if item is None:
        return
    owner, base, contract, iid = item
    carried = carry.item_of(carry.carrying_of(ctx.engine, owner.entity_id), weapon_action=base)
    if carried is None:
        return  # no physical inventory entry: no invented equipment
    from .item_uses import suppressed
    if contract["returning_inscription"] and suppressed(
            ctx.engine, owner.entity_id, carried["key"], "tianxia.treasure.enchantment.returning_inscription"):
        contract = {**contract, "returning_inscription": False}
    from .carry import weapon_grips
    drawn = base in weapon_grips(ctx.engine, owner)  # read before the throw leaves the hand
    if iid is not None:
        remove(ctx, owner, iid)
    ctx.engine._apply_condition(owner, carry.DROPPED, ctx.source, ctx.actor.entity_id,
        expires_on="UNTIL_REMOVED", data={"item_key": carried["key"], "item_name": carried["name"],
            "disables_action": base, "dropped_at": target.position.model_dump(mode="json")})
    # The throw leaves the hand: a stowed grip frees it for the next weapon (SHEETHANDS1).
    # Only a drawn weapon is stowed, so legacy bundles (no managed readiness) keep their policy.
    from .carry import set_weapon_readiness
    if drawn:
        set_weapon_readiness(ctx.engine, owner, base, False, source=ctx.source,
                             source_actor_id=ctx.actor.entity_id)
    ctx.damage_cache["thrown_copy"] = (owner.entity_id, base, contract, weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None)))
    reweigh(ctx)
    if not contract["returning_inscription"]:
        _automated_rider(ctx, f"{ctx.action.display_name}: the weapon lands at {target.display_name}'s space; pick it up before using it again.")


def return_inscription(ctx, target, hit, effect):
    thrown = ctx.damage_cache.pop("thrown_copy", None)
    if thrown is None or not thrown[2]["returning_inscription"]:
        return
    return_copy(ctx, thrown, "Returning Inscription", magical=True)


def _automated_rider(ctx, text):
    """Return-path outcomes are automated by the engine (no GM call); mark the rider so it is not read as a GM ruling."""
    ctx.engine._append_event("GM_RIDER", ctx.source, actor_id=ctx.actor.entity_id,
                             target_ids=tuple(t.entity_id for t in ctx.targets), payload={"automated": True, "rider": text})


def return_copy(ctx, thrown, label, *, magical=False, clear_path=False):
    owner = ctx.engine.state.actors[thrown[0]]
    from .item_uses import is_destroyed
    if is_destroyed(owner, weapon=thrown[1]):
        return  # A returning inscription cannot recreate a destroyed physical item.
    iid = next((iid for iid, c in owner.conditions.items()
                if c.data.get("disables_action") == thrown[1] and c.data.get("dropped_at")), None)
    if iid is None:
        return  # already taken or recovered during the attack
    # The throw stows its grip in release(); a returning weapon restores it below.
    # Explicit area prohibitions deny the item's magical return.
    spot = owner.conditions[iid].data["dropped_at"]
    from .gate2_runtime_models import Position
    if magical and ctx.engine.grid.distance_ft(ctx.actor.position, Position(**spot)) > carry.calls_within_ft(ctx.actor):
        return
    if clear_path:

        if not ctx.engine.grid.line_of_sight_between_cell_sets((Position(**spot),), ctx.engine._actor_cells(ctx.actor)):
            _automated_rider(ctx, f"{label} is blocked by Total Cover: the weapon stays where it landed; pick it up before using it again.")
            return
    for zone in ctx.engine.state.zones.values():
        rule = zone.trigger_profile.get("rule") or {}
        inside = any(cell.x == spot["x"] and cell.y == spot["y"] for cell in zone.affected_cells)
        if magical and zone.active and (rule.get("no_teleport") or rule.get("no_extradimensional_movement")) and inside:
            _automated_rider(ctx, "Returning Inscription is blocked: the weapon stays where it landed; pick it up before using it again.")
            return
    remove(ctx, owner, iid)
    # A returning weapon comes back to its grip; a thrown one was stowed above.
    from .carry import set_weapon_readiness
    if owner.equipment_readiness.get(thrown[1]) == 0:
        set_weapon_readiness(ctx.engine, owner, thrown[1], True, source=ctx.source,
                             source_actor_id=ctx.actor.entity_id)
    if owner.entity_id != ctx.actor.entity_id:
        ctx.engine._apply_condition(owner, carry.DROPPED, ctx.source, ctx.actor.entity_id,
            expires_on="UNTIL_REMOVED", data={"disables_action": thrown[1], "held_by": ctx.actor.entity_id})
    reweigh(ctx)
    _automated_rider(ctx, f"{label}: the weapon returns to {ctx.actor.display_name}'s hand without an action.")
