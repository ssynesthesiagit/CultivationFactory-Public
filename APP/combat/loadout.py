"""Which augments the next use of an ability carries (owner 2026-09-27: "Can more than one augment apply to a single use
(e.g. Greater + Persistent Darkness together, paying both)?" -- "Yes, any number").

Every combination of an ability's augments is compiled once (combat/factory_compiler.py _augment_combinations). A
fighter's choice is a condition that stays until changed (a free toggle per augment); a fight then offers only the
chosen combination, so choosing among many augments does not multiply the squares an area ability can be aimed at. A
fighter that has not chosen -- the AI, or a player who never opens the panel -- is offered the ability and each single
augment, as before.
"""

from __future__ import annotations

from typing import Any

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
        source = active_action(family, config, chosen(actor, family))
        if source is not None and source != family:
            selected[family] = source
    return selected


def hidden(engine: Any, actor: Any) -> set[str]:
    """The augmented versions of its abilities it is not offered now."""
    out: set[str] = set()
    for family, loadout in families(engine).get(actor.entity_id, []):
        combos = loadout.get("combos") or {}
        every = {family, *combos.values()}
        picked = chosen(actor, family)
        if picked is None:
            allowed = {family, *(combos[row["key"]] for row in loadout.get("augments") or [] if row["key"] in combos)}
        else:
            allowed = {active_action(family, loadout, picked)}
        out |= every - allowed
    # General targeting variants share their original action's availability.
    # They cannot bypass a chosen augment loadout or create duplicate families.
    out |= {action.source_definition_id for action in engine.action_catalog.values()
            if (action.parameters or {}).get('targeting_variant_of') in out}
    return out


def _augment_row(loadout: dict[str, Any], key: str) -> dict[str, Any]:
    return next((row for row in loadout.get("augments") or [] if row.get("key") == key), {})


def _excludes(loadout: dict[str, Any], key: str) -> set[str]:
    return set(_augment_row(loadout, key).get("excludes") or ())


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
    else:
        conflict = next((key for key in picked
                         if key in _excludes(loadout, augment) or augment in _excludes(loadout, key)), None)
        if conflict is not None:
            reason = (_augment_row(loadout, augment).get("exclude_reason")
                      or _augment_row(loadout, conflict).get("exclude_reason")
                      or "These ability improvements cannot be combined.")
            raise ValueError(reason)
        picked = [*picked, augment]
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

from .player_text import one_paragraph, plain
from .ext.needle import ask, checkpoint_id


def effect_text(effects: list[dict[str, Any]]) -> str:
    """Describe nested effects and saves, allowing a plug-in's complete text."""
    lines = []
    for effect in effects:
        # Some effect types (end_effect) carry on_success as a plain string such
        # as "suppress", so only dicts are effect rows and only lists nest.
        if not isinstance(effect, dict):
            continue
        if effect.get("evidence"):
            lines.append(plain(effect["evidence"]))
        if isinstance(effect.get("effects"), list):
            lines.append(effect_text(effect["effects"]))
        for branch, prefix in (("on_fail", "Failed save: "), ("on_success", "Successful save: ")):
            nested = effect.get(branch)
            if isinstance(nested, list) and nested:
                lines.append(prefix + effect_text(nested))
    return one_paragraph("\n".join(lines))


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
        if row.get("type") == "if_marked" and row.get("at") == "hit":
            return bool(ctx.damage_cache.get("_marks_at_hit", {}).get(subject.entity_id, {}).get(name))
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
        from .ext.attack_modifiers import automatic, chosen, family
        if not automatic(ctx.engine, ctx.actor) and chosen(ctx.actor, family(ctx), choice["id"]).get("family"):
            continue  # the persistent player row owns this decision now
        options = [option for option in choice["options"] if all(
            ctx.actor.resources.get(resource, 0) >= amount for resource, amount in option["costs"])]
        if not options:
            continue
        labels = {}
        for option in options:
            price = ", ".join(f"{amount} {resource.rsplit('.', 1)[-1].replace('_', ' ').title()}"
                              for resource, amount in option["costs"])
            labels[option["id"]] = f"{option['label']} (pay {price} for this hit). {effect_text(option['effects'])}"
        picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "paid_hit", choice["id"], target.entity_id),
            ctx.actor, "choice:needle.paid_hit", list(labels), labels=labels, allow_decline=True,
            target_id=target.entity_id, name=choice["name"], feature_id=choice["id"],
            prompt=f"{choice['name']}: {ctx.action.display_name} hit {target.display_name}. "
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
