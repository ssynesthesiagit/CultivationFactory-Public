"""Wondrous equipment shared by the compiler and table loadout."""

from .ability_scores import base_scores, effective_score


def given_item_key(index, item):
    """Retain an item's inventory key when earlier belongings are left behind."""
    return (item or {}).get("_equipment_key") or f"given.{index}"


def wondrous_equipment(kit, owner_items):
    """Stable inventory keys and carried treasure records, from either acquisition path."""
    purchases = kit.get("resolved_treasure_purchases") or {}
    for index, row in enumerate(purchases.get("wondrous") or []):
        if isinstance(row, dict) and not row.get("_left"):
            yield f"wondrous.{index}", row
    for index, item in enumerate(owner_items or []):
        if (item or {}).get("kind") == "wondrous":
            yield given_item_key(index, item), item["record"]


def project_ability_equipment(sheet, treasures, worn):
    """Project immediate combat statistics, leaving the underlying build unchanged."""
    bonuses = {}
    for key, row in treasures:
        bonus = row.get("ability_enhancement")
        if key in worn and bonus:
            bonuses.setdefault(bonus["ability"], []).append(bonus["bonus"])
    if not bonuses:
        return sheet
    base = base_scores(sheet)
    scores = {ability: effective_score(score, bonuses.get(ability, ())) for ability, score in base.items()}
    if scores == base:
        return sheet
    from .table_advance import recompute_from_abilities

    return recompute_from_abilities(sheet, base, scores, equipment=True)


# --- Folded from APP/combat/ext/forged_treasure.py (ENGINEIN2D).


from typing import Any



def _conditional_damage(ctx: Any, effect_row: dict[str, Any]) -> None:
    """Bonus on-hit damage gated on the target already bearing one of ``when_target_condition`` (condition ids end in
    the printed name, e.g. "condition:typed.charmed" -> "charmed"). Delegates the actual roll and commit to
    block_damage so it rolls, types and resists exactly like any other on-hit damage effect."""
    target = ctx.target
    wanted = set(effect_row.get("when_target_condition") or ())
    if target is None or not wanted:
        return
    if not any(condition.condition_id.rsplit(".", 1)[-1] in wanted for condition in target.conditions.values()):
        return
    from . import typed_executor

    typed_executor.block_damage(ctx, {**effect_row, "type": "damage"})

# --- Folded from APP/combat/ext/treasure_consumables.py (ENGINEIN2D).


from typing import Any


SPENT_PREFIX = "_consumable_round_spent."


def _burst(consumable_id: str, *, ability: str, dc: int, dice: str, damage_types: list[str], evidence: str,
           on_fail_extra: list[dict[str, Any]] | None = None, radius_ft: int = 10) -> dict[str, Any]:
    """One printed thrown burst: a sphere, one saving throw, full damage on a failure and half on a success.

    ``dice`` is the printed expression ("4d6"); it becomes the row's ``dice`` dict because
    ``typed_amounts.effect_dice`` reads that field, not a formula string.
    """
    count, _, sides = dice.partition("d")
    return {
        "consumable_id": consumable_id,
        "area": {"shape": "sphere", "size_ft": radius_ft, "centered_on_self": False, "exclude_self": True},
        "save": {"ability": ability, "dc": dc,
                 "on_fail": [*[{"type": "damage", "applies_to": "target",
                              "dice": {"count": int(count), "sides": int(sides or 0)},
                              "damage_types": [kind], "flat": 0, "duration": "instant", "evidence": evidence}
                             for kind in damage_types], *(on_fail_extra or [])],
                 "on_success": [{"type": "half_damage", "evidence": "half as much damage on a successful save"}]},
    }


# Combat Pellets: "Action; throw to N feet", the group's highest combat impact. Each printed batch is one
# detonation at a chosen point; the reach and activation below are the printed ones.
PELLET_BURSTS: dict[str, dict[str, Any]] = {
    "tianxia.treasure.consumable.011.dragon_furnace_explosive_pellet": {
        **_burst("tianxia.treasure.consumable.011.dragon_furnace_explosive_pellet", ability="dex", dc=13,
                 dice="4d6", damage_types=["fire"],
                 evidence="Creatures in the area make a DC 13 Dexterity saving throw, taking 4d6 fire damage on a "
                          "failed save or half as much on a successful save."),
        "range_ft": 60, "economy": "action", "object_effect": "ignite", "expected_damage": 14,
        "button": "Throw the pellet to a point within 60 feet; creatures in a 10-foot radius make a DC 13 Dexterity save and take 4d6 fire damage (half on a success)."},
    "tianxia.treasure.consumable.014.thunderclap_pellet": {
        **_burst("tianxia.treasure.consumable.014.thunderclap_pellet", ability="con", dc=13, dice="3d8",
                 damage_types=["thunder"],
                 evidence="Creatures in the area make a DC 13 Constitution saving throw. On a failed save, a "
                          "creature takes 3d8 thunder damage, is Deafened until the end of its next turn, and "
                          "cannot take Reactions until then.",
                 on_fail_extra=[{"type": "condition", "applies_to": "target", "condition": "deafened",
                                 "duration": "until_end_of_next_turn",
                                 "evidence": "is Deafened until the end of its next turn", "flat": 0,
                                 "damage_types": [], "ability": "none", "distance_ft": 0, "on": ""},
                                {"type": "reaction_denied", "applies_to": "target",
                                 "reaction_scope": "all", "until": "end_of_next_turn",
                                 "evidence": "cannot take Reactions until then", "flat": 0, "damage_types": [],
                                 "ability": "none", "condition": "none", "distance_ft": 0, "on": "",
                                 "duration": "until_end_of_next_turn"}]),
        "range_ft": 60, "economy": "action", "expected_damage": 13,
        "button": "Throw the pellet to a point within 60 feet; creatures in a 10-foot radius make a DC 13 Constitution save, taking 3d8 thunder damage (half on a success), and on a failure are Deafened and cannot take Reactions until the end of their next turn."},
    "tianxia.treasure.consumable.019.calamity_star_pellet": {
        **_burst("tianxia.treasure.consumable.019.calamity_star_pellet", ability="dex", dc=17, dice="6d8",
                 damage_types=["lightning", "force"], radius_ft=20,
                 evidence="Creatures in the area make a DC 17 Dexterity saving throw. On a failed save, a creature "
                          "takes 6d8 lightning damage and 6d8 force damage and falls Prone.",
                 on_fail_extra=[{"type": "condition", "applies_to": "target", "condition": "prone",
                                 "duration": "instant", "evidence": "falls Prone", "flat": 0, "damage_types": [],
                                 "ability": "none", "distance_ft": 0, "on": ""}]),
        "range_ft": 120, "economy": "action", "object_effect": "maximum_force", "expected_damage": 54,
        "button": "Throw the pellet to a point within 120 feet; creatures in a 20-foot radius make a DC 17 Dexterity save, taking 6d8 lightning plus 6d8 force damage and falling Prone on a failure (half damage and no new Prone condition on a success)."},
}

RECOVERY = "tianxia.treasure.consumable.001.nine_breath_recovery_pill"
FIREBOLT = "tianxia.treasure.consumable.023.firebolt_talisman"
FROST = "tianxia.treasure.consumable.012.frost_bloom_pellet"
SWIFT = "tianxia.treasure.consumable.021.swift_step_talisman"
CORROSIVE = "tianxia.treasure.consumable.015.bone_melting_corrosive_pellet"
EXTENSIONS: dict[str, dict[str, Any]] = {**PELLET_BURSTS,
    FROST: {**_burst("tianxia.treasure.consumable.012.frost_bloom_pellet", ability="con", dc=13,
                    dice="3d6", damage_types=["cold"], evidence="Creatures in the area make a DC 13 Constitution save; take 3d6 cold damage, or half on a success."),
            "range_ft": 60, "economy": "action", "expected_damage": 10, "effects": [{"type": "zone"}],
            "zone_spec": {"name": "Frost-Bloom", "shape": "sphere", "size_ft": 10,
                          "duration": {"kind": "minutes", "amount": 1}, "difficult": "all",
                          "triggers": [{"id": "treasure:frost_bloom", "name": "Frost-Bloom cold", "on": ["enter", "start"], "who": "hostile",
                                        "effects": [{"type": "damage", "applies_to": "target", "dice": {"count": 1, "sides": 6}, "damage_types": ["cold"]}]}]},
            "button": "Throw one pellet to a point within 60 feet. Creatures in a 10-foot radius make a DC 13 Constitution save against 3d6 cold damage (half on a success). For 1 minute the frost is Difficult Terrain and deals 1d6 cold damage to enemies entering it or starting their turn there, once per turn."},
    SWIFT: {"effects": [{"type": "treasure_free_step", "distance_ft": 20}],
            "economy": "bonus_action", "target_kind": "SELF", "range_ft": 0,
            "button": "Spend one talisman to move up to 20 feet without provoking Opportunity Attacks. Choose a reachable space."},
    CORROSIVE: {"effects": [{"type": "attack", "attack_kind": "cultivation_ranged", "count": 1,
                             "on_hit": [{"type": "damage", "dice": {"count": 4, "sides": 6}, "damage_types": ["acid"]}],
                             "on_miss": []}], "attack_bonus": 5, "economy": "action", "target_kind": "ANY_CREATURE", "range_ft": 60,
                "expected_damage": 14,
                "button": "Throw one pellet at a creature, unattended object, or Formation component within 60 feet (+5 to hit). A creature takes 4d6 acid damage on a hit; an object takes 24 acid damage."},
    RECOVERY: {"effects": [{"type": "healing", "applies_to": "self", "dice": {"count": 2, "sides": 8}, "flat": 2}],
               "economy": "bonus_action", "target_kind": "SELF", "range_ft": 0,
               "button": "Take one pill as a Bonus Action to regain 2d8 + 2 Hit Points."},
    FIREBOLT: {"effects": [{"type": "attack", "attack_kind": "cultivation_ranged", "count": 1,
                           "on_hit": [{"type": "damage", "dice": {"count": 4, "sides": 8}, "damage_types": ["fire"]}],
                           "on_miss": []}], "attack_bonus": 5, "economy": "action", "target_kind": "ANY_CREATURE", "range_ft": 90,
               "expected_damage": 18,
               "button": "Spend one talisman to attack a creature or object within 90 feet (+5 to hit); on a hit, deal 4d8 fire damage."},
}


def _purchased(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Consumable batches this fighter bought at creation, in purchase order (the sheet's own list)."""
    rows: list[dict[str, Any]] = []
    for entry in (info.get("owner_sheet") or {}).get("equipment") or []:
        kit = entry.get("starting_kit") if isinstance(entry, dict) else None
        if not isinstance(kit, dict):
            continue
        for row in (kit.get("resolved_treasure_purchases") or {}).get("consumables") or []:
            if isinstance(row, dict):
                rows.append(row)
    return rows


def batch_quantity(row: dict[str, Any]) -> int:
    """Uses in a purchased batch (printed ``batch_quantity``; a legacy row with none is a single use)."""
    return max(1, int(row.get("batch_quantity") or 1))


def remaining(actor: Any, consumable_id: str, quantity: int) -> int:
    """Uses left of a purchased batch: its printed count less this fight's integer spent flag."""
    spent = int((getattr(actor, "turn_flags", None) or {}).get(SPENT_PREFIX + str(consumable_id), 0))
    return max(0, int(quantity) - spent)


def _batch_sizes(info: dict[str, Any]) -> dict[str, int]:
    """Printed batch size per consumable_id this fighter bought, read from the same sheet rows."""
    sizes: dict[str, int] = {}
    for row in _purchased(info):
        key = str(row.get("consumable_id"))
        sizes[key] = sizes.get(key, 0) + batch_quantity(row)
    return sizes


def consumable_actions(info: dict[str, Any]) -> list[Any] | None:
    """Publish owned actions with fixed DC/attack bonus and pooled purchased stock."""
    from copy import deepcopy
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    made = []
    sizes = _batch_sizes(info)
    owned = {str(row.get("consumable_id")): row for row in _purchased(info)}
    for consumable_id, row in owned.items():
        spec = EXTENSIONS.get(consumable_id)
        if not spec:
            continue
        effects = deepcopy(spec.get("effects") or [])
        if "save" in spec:
            effects.insert(0, {"type": "save", **deepcopy(spec["save"])})
        # Spending belongs to the acting creature, even when the chosen square
        # is empty because a remembered target moved. The executor keeps
        # self-scoped accounting effects on location misses.
        effects.append({"type": "treasure_consumable_spend", "consumable_id": consumable_id,
                        "applies_to": "self"})
        numbers = dict(info["numbers"])
        if "save" in spec:
            numbers["save_dc"] = int(spec["save"]["dc"])
        if "attack_bonus" in spec:
            numbers["attack_bonus"] = int(spec["attack_bonus"])
        typed = {"source": f"consumable.{consumable_id}", "effects": effects, "numbers": numbers,
                 "area": deepcopy(spec.get("area") or {}), "duration": {"kind": "instant"}, "riders": [],
                 # A finishing hit must still charge the stock and resolve the printed object/zone clauses.
                 "hold_victory_until_resolved": True}
        if spec.get("zone_spec"):
            typed["zone_spec"] = deepcopy(spec["zone_spec"])
        params = {"typed": typed, "consumable_batch_quantity": sizes[consumable_id],
                  "description": spec["button"]}
        # Ordinary Gate 2/4 AI scoring consumes this per-target damage estimate;
        # Gate 2 multiplies area estimates by perceived hostile recipients.
        if spec.get("expected_damage") is not None:
            params["expected_damage"] = int(spec["expected_damage"])
        source = f"action:typed.{info['short']}.consumable.{consumable_id}"
        name = str(row.get("name") or "Consumable")
        made.append(ActionDefinition(source_definition_id=source, display_name=name, owner_id=info["actor_id"],
            economy=EconomyKind(spec["economy"].upper()), resolution_kind="TYPED",
            target_kind=spec.get("target_kind", "CELL"), range_ft=int(spec.get("range_ft", 60)), parameters=params))
    return made or None


def _stock_gate(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """Hide a consumable action once its purchased batch is spent; other actions are untouched."""
    if action is None:
        return None
    quantity = (getattr(action, "parameters", None) or {}).get("consumable_batch_quantity")
    source = str((((getattr(action, "parameters", None) or {}).get("typed") or {}).get("source")) or "")
    if quantity is None or not source.startswith("consumable."):
        return None
    if not remaining(actor, source[len("consumable."):], int(quantity)):
        return False
    from .control_modes import ai_controlled
    target = engine.state.actors.get(next(iter(getattr(candidate, "target_ids", ()) or ()), ""))
    if ai_controlled(engine, actor) and target is not None:
        effects = ((action.parameters or {}).get("typed") or {}).get("effects") or []
        self_benefit = target.entity_id == actor.entity_id and any(
            isinstance(row, dict) and row.get("type") in {"healing", "treasure_free_step"}
            for row in effects
        )
        beneficial = self_benefit
        if (target.team_id == actor.team_id) != beneficial:
            return False
    return True


def _spend(ctx: Any, effect_row: dict[str, Any]) -> None:
    """Charge one use of the purchased batch this activation consumed."""
    key = SPENT_PREFIX + str(effect_row.get("consumable_id"))
    ctx.actor.turn_flags[key] = int(ctx.actor.turn_flags.get(key, 0)) + 1
