"""Native pre-damage critical policy and scoped compatibility for typed providers."""
import itertools
import re
from contextlib import contextmanager
from typing import Any


def hits(natural, total, armor_class, threshold=20):
    """The shared current/replacement attack outcome; natural 1 always misses."""
    return natural != 1 and (natural >= min(threshold, 20) or total >= armor_class)


@contextmanager
def typed_scope(ctx, target, spec, effect):
    engine = ctx.engine
    previous = getattr(engine, '_typed_critical_scope', None)
    old_spec, old_effect = getattr(ctx, 'attack_spec', None), getattr(ctx, 'attack_effect', None)
    engine._typed_critical_scope = (ctx, target, spec)
    ctx.attack_spec, ctx.attack_effect = spec, effect
    try:
        yield
    finally:
        ctx.attack_spec, ctx.attack_effect = old_spec, old_effect
        engine._typed_critical_scope = previous


NEVER = 21  # "cannot score critical hits": no die reaches it (a natural 20 still hits)


def lowest(engine, attacker, target, spec, *, typed_ctx=None):
    answers = []
    frame = getattr(engine, '_typed_critical_scope', None)
    if typed_ctx is None and frame and frame[0].actor is attacker and frame[1] is target and frame[2] is spec:
        typed_ctx = frame[0]
    if typed_ctx is not None:
        answer = own_rows(typed_ctx, target)
        if answer is not None:
            answers.append(answer)
        answers.append(typed_ctx.attack_effect.get("lowest_critical", 20))  # printed on this very attack
        from .roll_modifiers import critical_ranges
        from .typed_executor import _attack_weapon
        held = critical_ranges(engine, attacker, _attack_weapon(typed_ctx, typed_ctx.attack_effect), target.entity_id, typed_ctx.typed.get("pair_role"))
        if NEVER in held:
            return NEVER
        answers.extend(held)
    if any(type(answer) is not int or not 2 <= answer <= 20 for answer in answers):
        raise ValueError('critical range requires an integer from 2 through 20')
    return min([20, *answers])


def qualifies(engine, attacker, target, spec, roll, intent, threshold):
    """Query additional critical causes only after a confirmed hit; never makes a hit."""
    if threshold == NEVER:
        return False
    from .condition_requirements import critical_condition
    answer = critical_condition(engine, attacker, target, spec, roll, intent)
    if answer is not None and type(answer) is not bool:
        raise ValueError('attack_critical_qualification requires a boolean')
    return (roll.natural_result or 0) >= threshold or answer is True


def resolve(engine, attacker, target, spec, roll, intent, source, threshold, *, qualified=None):
    from .loadout import confirmed_paid_roll
    critical = qualifies(engine, attacker, target, spec, roll, intent, threshold) if qualified is None else qualified
    if threshold != 20 or critical and (roll.natural_result or 0) < threshold:
        engine._append_event('ATTACK_CRITICAL_RESOLVED', source, actor_id=attacker.entity_id,
                             target_ids=(target.entity_id,), payload={'roll_id': roll.roll_id,
                             'critical_threshold': threshold, 'critical': critical, 'cancelled': False})
    spec['resolved_critical_cancelled'] = False
    # Consent belongs to the confirmed hit, before its damage roll and defenses.
    bonuses = [value for value in (selected_roll_bonus(engine, attacker, target, spec, intent, source),
                                   confirmed_paid_roll(engine, attacker, target, spec, intent, source))
               if value is not None]
    if any(type(value) is not int for value in bonuses):
        raise ValueError('confirmed_hit_roll_bonus requires an integer')
    if bonuses and spec.get('damage') is not None:
        dice = spec['damage']
        spec['damage'] = dice.model_copy(update={'modifier': dice.modifier + sum(bonuses)})
    return critical


def qualifying_pairs(engine: Any, actor: Any) -> list[tuple[str, str]]:
    """Enumerate allowed readied melee Lead weapons, including a Paired weapon itself."""
    from .carry import free_hands, weapon_grips, weapon_allowed
    singles = []
    pairs = []
    for identity, hands in weapon_grips(engine, actor).items():
        action = engine.action_catalog.get(identity)
        if action is None or weapon_allowed(engine, actor, action) is False:
            continue
        typed = action.parameters.get('typed') or {}
        properties = str((typed.get('weapon') or {}).get('properties') or '')
        if (typed.get('pair_role') != 'lead' or typed.get('range_ft')
                or re.search(r'\bTwo-Handed\b', properties, re.I)):
            continue
        if re.search(r'\bPaired\b(?! Method)', properties, re.I):
            pairs.append((identity, identity))
        elif hands == 1:
            singles.append(identity)
    if free_hands(engine, actor):
        singles.extend(aid for aid in actor.action_ids if (act := engine.action_catalog.get(aid))
                       and (act.parameters.get('typed') or {}).get('body_twin') and not (act.parameters.get('typed') or {}).get('uses'))
    return pairs + list(itertools.combinations(singles, 2))


def qualifying_pair(engine: Any, actor: Any) -> bool:
    """Whether any readied Qualifying Pair exists, using the same enumeration."""
    return bool(qualifying_pairs(engine, actor))


BLOCK = "critical_range"


def _compile(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != BLOCK:
        return None
    from .typed_amounts import by_cl

    return [{**row, **{key: value for key, value in spec.items() if key not in {"block", "resource", "why"}},
             "lowest": by_cl(spec.get("lowest_by_cl"), numbers, spec.get("lowest")), "keeps_compiling": True}]


def _weapon_fits(ctx: Any, wanted: str | None) -> bool:
    if not wanted:
        return True
    effect = getattr(ctx, "attack_effect", None) or {}
    unarmed = effect.get("attack_kind") == "unarmed" or ".natural." in str(ctx.source)
    if wanted == "unarmed":
        return unarmed
    if wanted == "unarmed_or_blade":
        if unarmed:
            return True
        from .factory_compiler import in_group

        # Integration variants seal a concrete eligible weapon selection. The
        # weapon stays integrated when its ordinary attack profile is selected.
        source = ctx.typed.get("source")
        return in_group(ctx.typed, "blade") and any(
            action.owner_id == ctx.actor.entity_id and "#integrated_" in action.source_definition_id
            and ((action.parameters or {}).get("typed") or {}).get("source") == source
            for action in ctx.engine.action_catalog.values())
    if isinstance(wanted, list):  # a weapon that is any of these (event_filters: "with")
        from .event_filters import weapon_words

        return bool(weapon_words(ctx.typed) & set(wanted))
    from .factory_compiler import in_group

    return in_group(ctx.typed, wanted)


def own_rows(ctx: Any, target: Any) -> int | None:
    from .stealth import stalks
    from .borrowed_abilities import loan_rows, shared_mark

    best = None
    for row in [*getattr(ctx.engine, "typed_passive_rows", {}).get(ctx.actor.entity_id, []), *loan_rows(ctx.engine, ctx.actor)]:
        if row.get("block") != BLOCK:
            continue
        if row.get("pair_role"):
            # A paired-strike critical row carries its identity in data (pair_role,
            # auto94): historical rows without auto94 stay deferred, and a live row
            # widens the range only below.
            if not row.get("auto94"):
                continue
            if (not qualifying_pair(ctx.engine, ctx.actor) or ctx.typed.get('opportunity_of')
                    or ctx.typed.get('reaction_attack') or ctx.engine.state.current_actor_id != ctx.actor.entity_id):
                continue
        if row.get("pair_role") and ctx.typed.get("pair_role") != row["pair_role"]:
            continue
        if row.get("while_state"):
            from .typed_executor import active

            if active(ctx.engine, ctx.actor, row["while_state"]) is None:
                continue
        if not _weapon_fits(ctx, row.get("weapons")):
            continue
        if row.get("mark") and not shared_mark(ctx.engine, ctx.actor, target, row["mark"]) or row.get("hidden") and not stalks(ctx.engine, ctx.actor):
            continue
        value = int(row.get("lowest") or 20)
        best = value if best is None else min(best, value)
    return best


# --- Additive on-hit attack modifier loadouts ---
"""Persistent player loadouts for reviewed additive on-hit attack modifiers.

The compiler calls capture() before losing its modifier composition records and
settings() after weapon delivery. Table presentation calls presentation(). These
public helpers share the same sealed metadata; no ability IDs or live authority
lookups are used at resolution. Legacy catalogs without that metadata are inert.
Explicit variants retain their choices, but pay and apply additive riders only on a hit.

Shared variant_modifiers(action, actions) checks final owned replacement controls;
variant_replaced() exposes the same check to settings and tabletop.auto_buttons,
including sealed catalogs that still carry an orphaned capture marker.
The existing candidate_allowed hook respects disabled controls for recorded human
seats only. Enabling a control restores every exact variant; AI and catalogs
without an owned replacement control retain their legacy candidates.

Shared helpers automatic(), chosen() and family() are used by paid_hit to route
configured players through the same parent preferences. factory_compiler uses
capture()/settings(); sound_strikes uses capture() for its melee weapon variants;
tabletop_service uses presentation(). All consumers use owned sealed metadata,
with no resolution change when that metadata is absent. Physical copies share
the unsuffixed item's preference; any possessed copy keeps its controls usable.
"""

import copy
import hashlib
import json
import re
from typing import Any


CONDITION = "condition:typed.attack_modifiers"


def temporal_prerequisite(row: dict[str, Any]) -> bool | None:
    """Keep hit-time mark gates embedded where the attack samples their marks."""
    if row.get("type") in ("if_marked", "if_not_marked") and row.get("at") == "hit":
        return False
    return None


def capture(base: dict[str, Any]) -> None:
    """Retain additive hit choices and payment alternatives on their parent."""
    def independent(rows):
        return all(temporal_prerequisite(row) is not False
                   and all(independent(row.get(field) or [])
                           for field in ("effects", "on_hit", "on_fail", "on_success"))
                   for row in rows if isinstance(row, dict))

    def has_attack(rows):
        return any(row.get("type") == "attack" or any(has_attack(row.get(field) or [])
            for field in ("effects", "on_hit", "on_fail", "on_success")) for row in rows if isinstance(row, dict))
    if not base["typed"].get("weapon") and not has_attack(base["typed"].get("effects") or []):
        return  # saving-throw abilities retain their existing shape/augment semantics
    groups = {g["id"]: copy.deepcopy(g) for g in base["typed"].get("attack_modifier_loadout") or []}
    for variant in base.get("variants") or []:
        part = variant.get("_compose") or {}
        modifier = part.get("modifier") or {}
        if part.get("when") != "hit" or not part.get("added") or part.get("traits"):
            continue
        if not independent(part["added"]):
            continue  # sequence declarations retain their original player route
        # Geometry, dice replacements and activation changes need their own
        # pre-attack semantics; never silently treat them as additive riders.
        if any(modifier.get(k) for k in ("add_range_ft", "row_set", "range_ft_by_cl", "area_size_ft", "add_area_ft",
                "economy", "replaces_effect_slot", "damage_die_steps", "damage_type", "extra_attacks", "target_requires_mark")):
            continue
        key = part["key"]
        name, _, label = part["name"].partition(": ")
        group = groups.setdefault(key, {"id": key, "name": name, "options": [],
                                        **{field: modifier[word] for field, word in (("one_of", "_one_of"), ("starts_on", "_starts_on"), ("while", "user_requires_state")) if modifier.get(word)}})
        effects = copy.deepcopy(part["added"])
        signature = json.dumps(effects, sort_keys=True)
        option = next((o for o in group["options"] if json.dumps(o["effects"], sort_keys=True) == signature), None)
        if option is None:
            option = {"id": str(len(group["options"])), "label": label or name, "effects": effects, "payments": []}
            group["options"].append(option)
        costs = {}
        for resource, amount in variant["costs"]:
            costs[resource] = costs.get(resource, 0) + amount
        for resource, amount in base["costs"]:
            costs[resource] = costs.get(resource, 0) - amount
        payment = [[resource, amount] for resource, amount in costs.items() if amount > 0]
        if payment not in option["payments"]:
            option["payments"].append(payment)
        variant["typed"]["attack_modifier_variant"] = base["action_id"]
        variant["typed"]["attack_modifier_selected"] = {
            key: {"option": option["id"], "payment": payment}}
    if groups:
        base["typed"]["attack_modifier_loadout"] = list(groups.values())


def automatic(engine: Any, actor: Any) -> bool:
    return (getattr(engine, "typed_control_modes", {}) or {}).get(actor.owner_id or actor.entity_id) == "LOCAL_AUTO"


def _item_family(source: str) -> str:
    """The unsuffixed action id names the item; .copyN names a physical copy."""
    return re.sub(r"\.copy[0-9]+$", "", source)


def family(ctx: Any) -> str:
    """Shared preference identity for attack_modifiers and paid_hit routing."""
    return ctx.typed.get("attack_modifier_family") or ctx.source


def chosen(actor: Any, family: str, group: dict[str, Any]) -> dict[str, Any]:
    """The saved choice of one attack modifier. The first of a category of which one applies per strike is on, unasked,
    until its owner picks another ("starts_on")."""
    saved = [condition.data for condition in actor.conditions.values() if condition.condition_id == CONDITION and condition.data.get("family") == family]
    for data in saved:
        if data.get("modifier") == group["id"]:
            return dict(data)
    if group.get("starts_on") and not any(data["on"] and data.get("one_of") == group["one_of"] for data in saved):
        return {"on": 1, "option": group["options"][0]["id"], "payment": next(iter(payment_choices(group))), "damage": "ask"}
    return {"on": 0, "option": "ask", "payment": "ask", "damage": "ask"}


def price(costs: list, *, name_pool: bool = False) -> str:
    """Printed CP shorthand; hit-time quotes also identify the paying Path pool."""
    parts = []
    for resource, amount in costs:
        pool = resource.rsplit(".", 1)[-1].replace("_", " ").title()
        if resource in ("resource:core.qi", "resource:core.resonance"):
            pool = f"{pool} (Cultivation Points)" if name_pool else "CP"
        parts.append(f"{amount} {pool}")
    return " + ".join(parts) or "Free"


def damage_types(effects: list) -> list[str]:
    kinds = []
    for row in effects:
        if not isinstance(row, dict):
            continue
        if row.get("type") in ("damage", "extra_damage") and len(row.get("damage_types") or []) > 1:
            kinds.extend(row["damage_types"])
        for field in ("on_fail", "on_success", "on_hit", "effects"):
            nested = row.get(field)
            # Some effect types (end_effect) use on_success as a plain string such as
            # "suppress"; only a nested list of effects carries damage types.
            if isinstance(nested, list):
                kinds.extend(damage_types(nested))
    return list(dict.fromkeys(kinds))


def payment_choices(group: dict) -> dict[str, list]:
    """Stable group-wide prices; equal indices never mean different costs.

    Used by settings, presentation and hit resolution. First-option indices
    stay unchanged for existing sealed catalogs and persisted preferences.
    """
    payments = []
    for option in group["options"]:
        for payment in option["payments"]:
            if payment not in payments:
                payments.append(payment)
    return {str(i): payment for i, payment in enumerate(payments)}


def description(group: dict) -> str:
    """The rider's printed rule and what each condition it names does."""
    from .loadout import rule_text
    from .condition_text import condition_reading
    from .display_text import one_paragraph
    notes = []
    def visit(rows):
        for row in rows:
            # Some branches carry plain strings such as on_success="suppress".
            if not isinstance(row, dict):
                continue
            rule = condition_reading(row.get("condition")) if row.get("type") == "condition" else None
            if rule and rule[1]:
                notes.append(f"{rule[0]}: {rule[1]}")
            for field in ("effects", "on_hit", "on_fail", "on_success"):
                nested = row.get(field)
                if isinstance(nested, list):
                    visit(nested)
    for option in group["options"]:
        visit(option["effects"])
    return one_paragraph("\n".join([rule_text(group["id"]), *dict.fromkeys(notes)]))


def settings(actions: list[Any]) -> list[Any]:
    """Add free settings once per parent/talent, never one per payment variant."""
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    added = []
    actions = list(actions)
    parents = {a.source_definition_id: a for a in actions}
    for index, action in enumerate(actions):
        typed = action.parameters.get("typed") or {}
        parent = parents.get(typed.get("variant_of"))
        if parent is None or parent.owner_id != action.owner_id:
            continue
        groups = (parent.parameters.get("typed") or {}).get("attack_modifier_loadout") or []
        if not groups:
            continue
        # Final delivery owns declaration costs. Move captured additive riders
        # out of the executable tree and price, not around admission checks.
        # An explicit variant owns its declared option/payment. Parent attacks
        # use the saved hit-time preferences, including deferred Ask-me choices.
        selected = typed.get("attack_modifier_selected") or {}
        if selected:
            from .action_variants import cost_delta
            def without_riders(rows):
                result = []
                for row in rows:
                    if not isinstance(row, dict):
                        result.append(row)
                        continue
                    if row.get("source_modifier") in selected:
                        continue
                    row = copy.deepcopy(row)
                    for field in ("effects", "on_hit", "on_miss", "on_fail", "on_success"):
                        if isinstance(row.get(field), list):
                            row[field] = without_riders(row[field])
                    result.append(row)
                return result
            typed["effects"] = without_riders(typed.get("effects") or [])
            costs = cost_delta(action.costs, [p for choice in selected.values() for p in choice["payment"]])
            identity = action.variant
            if identity:
                identity = identity.model_copy(update={"choices": tuple(
                    choice.model_copy(update={"costs": ()})
                    if choice.axis in {"payment", *("modifier:" + key for key in selected)} else choice
                    for choice in identity.choices)})
            action = action.model_copy(update={"costs": costs, "variant": identity})
            actions[index] = action
        # Single variants precede capture. Other embedded modifiers still use
        # their own delivery; only detached groups use the hit-time resolver.
        embedded = set((typed.get("modifier") or {}).get("id", "").split("+"))
        for modifier in typed.get("selected_modifiers") or []:
            embedded.update(modifier.get("id", "").split("+"))
        typed["attack_modifier_family"] = _item_family(parent.source_definition_id)
        typed["attack_modifier_loadout"] = copy.deepcopy([g for g in groups if g["id"] not in embedded or g["id"] in selected])
        for group in typed["attack_modifier_loadout"]:
            if group["id"] in selected and not selected[group["id"]]["payment"]:  # in the price already, or free
                for option in group["options"]:
                    option["payments"] = [[]]
    copy_families = {item for source in parents if (item := _item_family(source)) != source}
    for action in actions:
        typed = action.parameters.get("typed") or {}
        groups = typed.get("attack_modifier_loadout") or []
        if typed.get("variant_of") or not groups:
            continue
        source = action.source_definition_id
        item = _item_family(source)
        if item in copy_families:
            typed["attack_modifier_family"] = item
        if source != item:
            continue  # Copies deliver hits; only the item owns controls.
        for group in groups:
            stem = item + ".rider." + hashlib.sha256(group["id"].encode()).hexdigest()[:8]
            payments = payment_choices(group)
            rule = description(group)
            fields = {"option": [(o["id"], o["label"]) for o in group["options"]],
                      "payment": [(key, price(p)) for key, p in payments.items()],
                      "damage": [(kind, kind.title()) for kind in damage_types([row for option in group["options"] for row in option["effects"]])]}
            for field, values in {"on": [("toggle", group["name"])], **fields}.items():
                if field != "on":
                    values = [("ask", "Ask me when it hits"), *values]
                for value, label in values:
                    spec = {"family": item, "modifier": group["id"], "name": group["name"], "field": field, "value": value}
                    setting_text = (f"Turn {group['name']} on or off for {action.display_name}. Choosing is free and stays until changed. "
                                   "It applies only on a qualifying hit; pay the chosen cost for each use. A miss costs nothing. "
                                   "CP means Cultivation Points, paid from your Path resource. "
                                   + rule)
                    added.append(ActionDefinition(source_definition_id=f"{stem}.{field}.{value}", display_name=f"{group['name']}: {label}",
                        owner_id=action.owner_id, economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                        parameters={"typed": {"effects": [{"type": "attack_modifier_setting", **spec}], "numbers": typed.get("numbers") or {},
                                              "duration": {"kind": "instant"}, "riders": []},
                                    "attack_modifier_setting": spec, "setting_only": True, "player_only": True,
                                    **({"requires_held_weapon": action.parameters["requires_held_weapon"]}
                                       if action.parameters.get("requires_held_weapon") else {}),
                                    "setting_description": setting_text, "expected_damage": 0} ))
    # Capture precedes final delivery. Some maneuvers deliberately emit only
    # talent variants, so their captured parent never becomes a usable action.
    # Hide a legacy route only when its owner's replacement toggle exists.
    index = modifier_index([*actions, *added])
    for action in actions:
        typed = action.parameters.get("typed") or {}
        parent_id = typed.get("attack_modifier_variant")
        if parent_id and not variant_replaced(action, index):
            typed.pop("attack_modifier_variant", None)
    return [*actions, *added]


def _value(row: Any, field: str) -> Any:
    return row.get(field) if isinstance(row, dict) else getattr(row, field, None)


def modifier_index(actions: Any) -> tuple[dict, set]:
    """What variant_modifiers looks up: the attacks with attached modifiers by owner and id, and which of their modifiers
    have a toggle. Accepts compiled model rows or sheet bundle dictionaries."""
    parents, toggles = {}, set()
    for row in actions:
        parameters, owner = _value(row, "parameters") or {}, _value(row, "owner_id")
        typed, setting = parameters.get("typed") or {}, parameters.get("attack_modifier_setting")
        if typed.get("attack_modifier_loadout"):
            parents.setdefault((owner, _value(row, "source_definition_id")), typed)
        if setting and setting.get("field") == "on":
            toggles.add((owner, setting.get("family"), setting["modifier"]))
    return parents, toggles


def variant_modifiers(action: Any, index: tuple[dict, set]) -> list[dict]:
    """Owned parent groups controlling modifiers embedded in a captured variant.

    Shared by candidate admission and sheet replacement checks; missing parents/toggles are inert.
    """
    typed = (_value(action, "parameters") or {}).get("typed") or {}
    parent_id = typed.get("attack_modifier_variant")
    if not parent_id:
        return []
    parents, toggles = index
    owner = _value(action, "owner_id")
    parent = parents.get((owner, parent_id))
    if parent is None or parent.get("variant_of"):
        return []
    modifiers = set((typed.get("modifier") or {}).get("id", "").split("+"))
    for modifier in typed.get("selected_modifiers") or []:
        modifiers.update(modifier.get("id", "").split("+"))
    item = _item_family(parent_id)
    return [group for key, group in {g["id"]: g for g in parent["attack_modifier_loadout"]}.items() if key in modifiers and (owner, item, key) in toggles]


def variant_replaced(action: Any, index: tuple[dict, set]) -> bool:
    """True only when a captured variant has an owned usable parent/toggle."""
    return bool(variant_modifiers(action, index))


def enabled_variant(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A human loadout cannot silently bypass its disabled rider via a variant.

    Only captured variants with owned replacement controls participate. Settings,
    plain attacks, orphan variants and all built-in AI routes remain unchanged.
    """
    typed = (getattr(action, "parameters", {}) or {}).get("typed") or {}
    parent_id = typed.get("attack_modifier_variant")
    if not parent_id or action.owner_id != actor.entity_id:
        return None
    mode = (getattr(engine, "typed_control_modes", {}) or {}).get(actor.entity_id)
    if mode not in {"MANUAL", "SUGGESTED"}:
        return None  # No recorded human seat: preserve legacy engine/AI catalogs.
    from .catalog_queries import catalog_fact
    for group in variant_modifiers(action, catalog_fact(engine, "modifier_index", lambda catalog: modifier_index(catalog.values()))):
        saved = chosen(actor, _item_family(parent_id), group)
        if not saved["on"] and not (group.get("legacy_paid") and not saved.get("family")):
            return False
    return None


def _possessed_families(engine, actor):
    from .read_queries import shared_query
    from .weapon_delivery import available_weapons

    return shared_query(engine, ("attack_modifier_possession", id(actor)),
                        lambda: {_item_family(source) for source in available_weapons(engine, actor)},
                        refs=(actor,))


def _shared_setting_available(engine, actor, parent):
    # A canonical row with an explicit self-family shares its settings with
    # physical copies. The row defines the schema, not which copy must be held.
    source = parent.source_definition_id
    typed = parent.parameters.get("typed") or {}
    return (typed.get("attack_modifier_family") != source
            or source in _possessed_families(engine, actor))


def possessed_setting(engine, actor, candidate, action):
    spec = (getattr(action, "parameters", {}) or {}).get("attack_modifier_setting")
    if spec and (parent := engine.action_catalog.get(spec["family"])) is not None:
        if not _shared_setting_available(engine, actor, parent):
            return False
    return None


def in_play(engine: Any, actor: Any, family: str, groups: list[dict[str, Any]], category: str) -> list[str]:
    """The chosen modifiers of a category that apply to one strike: the last one chosen, and as many more or fewer as the
    condition rule ``at_once`` {category: n} says."""
    from .typed_executor import condition_rules

    most = 1 + sum((rule.get("at_once") or {}).get(category, 0) for rule in condition_rules(actor, engine=engine))
    order = [c.data.get("modifier") for c in actor.conditions.values() if c.condition_id == CONDITION and c.data.get("family") == family]
    on = sorted((g["id"] for g in groups if g.get("one_of") == category and chosen(actor, family, g)["on"]),
                key=lambda key: order.index(key) if key in order else -1)
    return on[-most:] if most > 0 else []


def set_choice(ctx: Any, row: dict[str, Any]) -> None:
    parent = ctx.engine.action_catalog.get(row["family"])
    if (parent is None or parent.owner_id != ctx.actor.entity_id
            or not _shared_setting_available(ctx.engine, ctx.actor, parent)):
        return
    groups = (parent.parameters.get("typed") or {}).get("attack_modifier_loadout") or []
    group = next((g for g in groups if g["id"] == row["modifier"]), None)
    if group is None:
        return
    valid = {"on": ["toggle"], "option": ["ask", *(o["id"] for o in group["options"])],
             "payment": ["ask", *payment_choices(group)],
             "damage": ["ask", *damage_types([e for o in group["options"] for e in o["effects"]])]}
    if row["value"] not in valid.get(row["field"], []):
        return
    data = chosen(ctx.actor, row["family"], group)
    if not data.get("family") and any(g["id"] == row["modifier"] and g.get("legacy_paid") for g in groups):
        data["on"] = 1
    data.update(family=row["family"], modifier=row["modifier"], label=row["name"], one_of=group.get("one_of"),
                reading="Attack modifier choices stay until changed; only a qualifying hit pays the selected cost.")
    data[row["field"]] = 1 - int(data.get("on", 0)) if row["field"] == "on" else row["value"]
    changed = {row["modifier"]}
    for iid, condition in list(ctx.actor.conditions.items()):
        if condition.condition_id == CONDITION and condition.data.get("family") == row["family"] and condition.data.get("modifier") in changed:
            del ctx.actor.conditions[iid]
            ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                                     payload={"condition_id": CONDITION, "instance_id": iid})
    ctx.engine._apply_condition(ctx.actor, CONDITION, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED", data=data)
    if data["on"] and group.get("one_of"):  # what no longer fits beside it is put down
        fits = in_play(ctx.engine, ctx.actor, row["family"], groups, group["one_of"])
        for g in groups:
            if g["id"] not in fits and g.get("one_of") == group["one_of"] and g["id"] != row["modifier"] and chosen(ctx.actor, row["family"], g)["on"]:
                set_choice(ctx, {**row, "modifier": g["id"], "name": g["name"], "field": "on", "value": "toggle"})


def settings_batch_key(action: Any) -> tuple | None:
    """Approve only absolute rider selections; toggles keep the combat route."""
    spec = (action.parameters or {}).get("attack_modifier_setting")
    effects = ((action.parameters or {}).get("typed") or {}).get("effects") or []
    if (not spec or spec.get("field") not in {"payment", "option", "damage"}
            or effects != [{"type": "attack_modifier_setting", **spec}]):
        return None
    return spec["family"], spec["modifier"], spec["field"]


def composition(action):
    """Draft toggles are parity changes, bound to an immutable fight version."""
    spec = (action.parameters or {}).get("attack_modifier_setting")
    effects = ((action.parameters or {}).get("typed") or {}).get("effects") or []
    if (not spec or effects != [{"type": "attack_modifier_setting", **spec}]
            or spec.get("field") not in {"on", "payment", "option", "damage"}):
        return None
    return {"key": ["attack_modifier", spec["family"], spec["modifier"], spec["field"]],
            "mode": "toggle" if spec["field"] == "on" else "select", "family": spec["family"]}


def select(ctx, target, group, field, values, saved, *, allow_decline=True):
    if saved != "ask":
        return saved if saved in values else None
    if len(values) == 1 and not allow_decline:
        return next(iter(values))
    from .needle import ask, checkpoint_id
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "attack_modifier", group["id"], field, target.entity_id),
        ctx.actor, "choice:needle.attack_modifier", list(values), labels=values, allow_decline=allow_decline,
        target_id=target.entity_id, name=group["name"], feature_id=group["id"],
        prompt=f"{group['name']}: {ctx.action.display_name} hit {target.display_name}. Choose {field}. "
               + ("You may decline this rider. " if allow_decline else "The target failed its saving throw. ")
               + "This rider is paid once per qualifying hit. CP means Cultivation Points, paid from your Path resource. "
               + description(group))
    return next((key for key in values if key in picked), None)


def failed_save_menu(group: dict, options: dict) -> list | None:
    """Defer a choose-one failed-save branch until that save actually fails.

    Only identical common effects qualify; menus changing the whole activation
    retain their ordinary on-hit selection. The selected branch uses the same
    transactional choice transport and original reviewed effect rows.
    """
    skeletons = []
    for option in options.values():
        rows = copy.deepcopy(option['effects'])
        for row in rows:
            if row.get('type') == 'save':
                row['on_fail'] = []
        skeletons.append(json.dumps(rows, sort_keys=True))
    if len({json.dumps(o['payments'], sort_keys=True) for o in options.values()}) != 1 or len(set(skeletons)) != 1 or not any(row.get('type') == 'save' and row.get('on_fail')
                                          for option in options.values() for row in option['effects']):
        return None
    effects = copy.deepcopy(next(iter(options.values()))['effects'])
    for index, row in enumerate(effects):
        if row.get('type') == 'save':
            row['on_fail'] = [{'type': 'attack_modifier_failed_choice', 'group': {'id': group['id'], 'name': group['name']},
                'options': [{'id': key, 'label': option['label'], 'effects': copy.deepcopy(option['effects'][index].get('on_fail') or [])}
                            for key, option in options.items()]}]
    return effects


def failed_choice(ctx: Any, row: dict) -> None:
    from .typed_executor import run_effects
    options = {o['id']: o for o in row['options']}
    picked = select(ctx, ctx.target, {**row['group'], 'options': row['options']}, 'failed-save effect',
                    {key: o['label'] for key, o in options.items()}, 'ask', allow_decline=False)
    if picked is not None:
        run_effects(ctx, options[picked]['effects'])


def selected_roll_bonus(engine, attacker, target, spec, intent, source):
    """Resolve fixed and Ask-me loadouts through the same confirmed-hit delivery.

    The typed scope is an explicit context bridge, never an engine replacement.
    Mixed menus retain their selected non-roll effects for after_hit_choice.
    """
    frame = getattr(engine, "_typed_critical_scope", None)
    if not frame or frame[0].actor is not attacker or frame[0].source != source:
        return None
    ctx = frame[0]
    if automatic(engine, attacker) and not ctx.typed.get("attack_modifier_selected"):
        return None
    from .roll_modifiers import is_roll_modifier
    groups = [g for g in ctx.typed.get("attack_modifier_loadout") or []
              if any(is_roll_modifier(row) for o in g["options"] for row in o["effects"])]
    if not groups:
        return None
    ctx.damage_cache["_selected_hit_loadouts"] = {}
    return apply_selected(ctx, target, "other", roll_groups=groups)


def apply_selected(ctx: Any, target: Any, kind: str, *, roll_groups=None, _groups=None):
    """Record distinct confirmed choices per target for turn requirements such as ``riders 2 Form``."""
    from .typed_executor import _walk_rows
    if roll_groups is None and ctx.attack_damage_context is not None:
        target = ctx.engine.state.actors[ctx.attack_damage_context.target_id]
    selected = ctx.typed.get("attack_modifier_selected") or {}
    auto = automatic(ctx.engine, ctx.actor)
    if (auto and not selected) or not target.active:
        return
    from .loadout import apply_paid_effects, effect_can_apply
    from .roll_modifiers import is_roll_modifier, fold_confirmed_rows
    hit_ctx = ctx.on_hit_context(target)
    total = 0
    held = ctx.damage_cache.setdefault("_selected_hit_loadouts", {})
    if roll_groups is None:
        for source, (costs, effects) in list(held.items()):
            if effects:
                apply_paid_effects(ctx, target, source, [], effects)
            held[source] = (costs, [])
    from .event_filters import _in_state
    from .hit_settlement import consequence, produces
    for group in (roll_groups if roll_groups is not None else _groups if _groups is not None else ctx.typed.get("attack_modifier_loadout") or []):
        if group["id"] in held:
            continue
        if roll_groups is None and _groups is None and not any(produces(row) for o in group["options"] for row in o["effects"]):
            consequence(ctx, lambda group=group: apply_selected(ctx, target, kind, _groups=[group]))
            continue
        if roll_groups is not None:
            held[group["id"]] = ([], [])  # Declining must not ask again after damage.
        saved = chosen(ctx.actor, family(ctx), group)
        explicit = selected.get(group["id"])
        if auto and explicit is None:
            continue
        if explicit is not None:
            saved = {**saved, "on": 1, "option": explicit["option"], "payment": next(
                (key for key, p in payment_choices(group).items() if p == explicit["payment"]), "ask")}
        if not explicit and group.get("legacy_paid") and not saved.get("family"):
            continue  # retain the established Ask-me transport until configured
        if group.get("one_of") and explicit is None and group["id"] not in in_play(
                ctx.engine, ctx.actor, family(ctx), ctx.typed["attack_modifier_loadout"], group["one_of"]):
            continue
        if not saved["on"] or group.get("while") and not _in_state(ctx.engine, ctx.actor, ctx.actor, group["while"]):
            continue
        eligible = {o["id"]: o for o in group["options"] if any(effect_can_apply(hit_ctx, e) for e in o["effects"])}
        options = {key: o for key, o in eligible.items()
                   if any(ctx.engine._can_pay(ctx.actor, payment) for payment in o["payments"])}
        if not options:
            if eligible:
                from .history_feed import note
                note(ctx.engine, group["id"], ctx.actor,
                     f"{group['name']}: {ctx.action.display_name} hit {target.display_name}, "
                     f"but you cannot afford {' or '.join(price(p, name_pool=True) for p in payment_choices(group).values())}. "
                     "The add-on does not apply.")
            continue
        deferred = failed_save_menu(group, options) if saved['option'] == 'ask' else None
        oid = (next(iter(options)) if deferred is not None else select(ctx, target, group, "effect",
                {k: o['label'] for k, o in options.items()}, saved["option"]))
        if oid is None:
            continue
        option = options[oid]
        option_payments = {key: p for key, p in payment_choices(group).items() if p in option["payments"]}
        payments = {key: p for key, p in option_payments.items() if ctx.engine._can_pay(ctx.actor, p)}
        if not payments:
            continue
        payment_choice = saved["payment"] if saved["payment"] in payments else "ask"
        pid = select(ctx, target, group, "payment", {k: price(p, name_pool=True) for k, p in payments.items()}, payment_choice)
        if pid is None:
            continue
        # A deferred failed-save menu is still an optional activation. When
        # neither payment nor damage type asks, retain consent before spending.
        if deferred is not None and payment_choice != 'ask' and (saved['damage'] in damage_types(deferred) or not damage_types(deferred)):
            if select(ctx, target, group, "activation", {"use": f"Apply this rider: pay {price(payments[pid], name_pool=True)} for this hit"}, 'ask') is None:
                continue
        effects = deferred if deferred is not None else copy.deepcopy(option["effects"])
        kinds = damage_types(effects)
        if kinds:
            damage_choice = saved["damage"] if saved["damage"] in kinds else "ask"
            damage = select(ctx, target, group, "damage type", {k: k.title() for k in kinds}, damage_choice)
            if damage is None:
                continue
            for row in _walk_rows(effects):
                if damage in (row.get("damage_types") or []):
                    row["damage_types"] = [damage]
        if group.get("one_of"):
            ctx.actor.turn_flags[f"rider:{target.entity_id}:{group['one_of']}:{group['id']}"] = True
        if roll_groups is not None:
            bonus_rows = [row for row in effects if is_roll_modifier(row)]
            total += fold_confirmed_rows(ctx, target, bonus_rows)
            for resource, amount in payments[pid]:
                ctx.engine._spend_resource(ctx.actor, resource, amount, group["id"])
            held[group["id"]] = (payments[pid], [row for row in effects if not is_roll_modifier(row)])
        else:
            apply_paid_effects(ctx, target, group["id"], payments[pid], effects)
    return total


def project_rows(actions, actor_id, saved, affected_sources):
    """Project defaults use the same rider renderer as a live fight."""
    from types import SimpleNamespace
    grouped = {}
    for source in saved:
        spec = actions[source].parameters.get("attack_modifier_setting")
        if not spec:
            continue
        data = grouped.setdefault((spec["family"], spec["modifier"]), {
            "family": spec["family"], "modifier": spec["modifier"], "on": 0,
            "option": "ask", "payment": "ask", "damage": "ask"})
        data[spec["field"]] = spec["value"]
    actor = SimpleNamespace(entity_id=actor_id, conditions={str(i): SimpleNamespace(
        condition_id=CONDITION, data=data) for i, data in enumerate(grouped.values())})
    # The stub is a genesis projection (no recorded change), so its revision
    # fields carry the FightState defaults the catalog index reads.
    engine = SimpleNamespace(action_catalog=actions,
                             state=SimpleNamespace(actors={actor_id: actor}, state_version=0, event_sequence=0))
    if affected_sources:
        return batch_rows(engine, actor_id, affected_sources)
    out = {}
    presentation(None, engine, out)
    return [row for entry in out.get(actor_id, []) for row in entry.get("modifiers", [])]


def batch_rows(engine: Any, actor_id: str, sources: list[str]) -> list[dict]:
    """Shared settings_service view: rerender only affected families with the existing renderer."""
    families = {spec["family"] for source in sources
                if (spec := engine.action_catalog[source].parameters.get("attack_modifier_setting"))}
    if not families:
        return []
    out = {}
    presentation(None, engine, out, families=families)
    return [row for entry in out.get(actor_id, []) for row in entry.get("modifiers", [])]


def presentation(menu: dict | None, engine: Any, out: dict, *, families: set[str] | None = None) -> None:
    """Add modifier rows/selectors to the existing Darkness Options transport."""
    # Settings select future on-hit behaviour, not the exact legal variant
    # candidate (including its targets, destination and options). Keep each
    # issued action group admitted by the human loadout gate so human and
    # model-seat pages can select every enabled route.
    choices = {}
    for group in (menu or {}).get("actions") or []:
        action = engine.action_catalog.get(group["source_definition_id"])
        spec = (getattr(action, "parameters", {}) or {}).get("attack_modifier_setting")
        if spec and group.get("options"):
            choices[action.source_definition_id] = group["options"][0]["candidate_id"]
            group["shape"] = spec["family"]
    settings_of: dict = {}
    for action in engine.action_catalog.values():
        if spec := action.parameters.get("attack_modifier_setting"):
            settings_of.setdefault((spec["family"], spec["modifier"]), []).append(action)
    for action in engine.action_catalog.values():
        typed = action.parameters.get("typed") or {}
        modifiers = typed.get("attack_modifier_loadout") or []
        if typed.get("variant_of") or not modifiers:
            continue
        source = action.source_definition_id
        item = _item_family(source)
        if source != item or (families is not None and item not in families):
            continue
        actor = engine.state.actors.get(action.owner_id)
        if actor is None or not _shared_setting_available(engine, actor, action):
            continue
        if action.parameters.get("requires_held_weapon") and source not in _possessed_families(engine, actor):
            continue  # A borrowed action names one exact physical weapon, as before.
        for modifier in modifiers:
            settings_ = settings_of.get((item, modifier["id"]), ())
            toggle = next((a for a in settings_ if a.parameters["attack_modifier_setting"]["field"] == "on"), None)
            if toggle is None:
                continue  # an Opportunity Attack uses the existing off-turn Ask-me flow
            rows = out.setdefault(action.owner_id, [])
            entry = next((e for e in rows if e["base"] == item), None)
            if entry is None:
                entry = {"base": item, "name": action.display_name, "zone": None, "options": [],
                         "augments": [], "current": None, "augments_label": None, "clear_candidate": None}
                rows.append(entry)
            saved = chosen(actor, item, modifier)
            if modifier.get("legacy_paid") and not saved.get("family"):
                saved["on"] = 1
            selectors = []
            selected = next((o for o in modifier["options"] if o["id"] == saved["option"]), None)
            applicable = {
                "payment": {key for key, p in payment_choices(modifier).items() if selected is None or p in selected["payments"]},
                "damage": set(damage_types(selected["effects"])) if selected else None,
            }
            for field, label in (("payment", "Pay on hit"), ("option", "Effect on hit / failed save"), ("damage", "Damage type")):
                all_options = [{"value": a.parameters["attack_modifier_setting"]["value"], "label": a.display_name.split(": ", 1)[-1],
                         "button_id": f"act:{a.source_definition_id}", "candidate_id": choices.get(a.source_definition_id)}
                        for a in settings_ if a.parameters["attack_modifier_setting"]["field"] == field]
                opts = [o for o in all_options if field not in applicable or applicable[field] is None
                        or o['value'] == 'ask' or o['value'] in applicable[field]]
                if len(opts) > 1:
                    current = saved[field] if any(o["value"] == saved[field] for o in opts) else "ask"
                    allowed = {}
                    for option in modifier['options']:
                        values = ({key for key, p in payment_choices(modifier).items() if p in option['payments']}
                                  if field == 'payment' else set(damage_types(option['effects'])) if field == 'damage' else None)
                        if values is not None:
                            allowed[option['id']] = sorted({'ask', *values})
                    selectors.append({"field": field, "label": label, "current": current, "options": opts,
                                      "all_options": all_options, "allowed_by_effect": allowed})
            entry.setdefault("modifiers", []).append({"name": modifier["name"], "on": bool(saved["on"]), "selectors": selectors,
                "button_id": f"act:{toggle.source_definition_id}", "candidate_id": choices.get(toggle.source_definition_id),
                "description": description(modifier),
                "cost": " or ".join(price(p) for p in payment_choices(modifier).values())})
