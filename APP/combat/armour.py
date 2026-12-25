"""What a character is wearing, and what that armour gives them, read in one place.

Who uses this module:

* ``combat.factory_compiler`` — the single Armor Class computation
  (``armor_class``) and the walking Speed (``speed_penalty_ft``).  The AC that
  lands on the compiled actor template is the same number every later reader
  shows, so the character sheet and the table never disagree.
* ``character_sheet.service`` — the owner-facing sheet's Armor Class and Speed
  (``sheet_facts``), which runs the same calls in the same order, so the sheet
  shows what the fight will use rather than the unarmored projection.
* anything else that needs to answer "what is this character wearing?" without
  re-reading the two different places a starting kit can hold armour.

A starting kit holds armour two ways, and both have always counted:

* ``resolved_treasure_armor`` — a graded treasure chassis the player was given,
  with a ``chassis`` record and a ``refinement_bonus``;
* ``items`` — plain entries in the pinned mundane equipment catalog, which is
  also where the starting kit's own Shield lives.

D&D 5.5e (2024) rules this module implements, in the owner's words where they
exist:

* Armour AC replaces the unarmored calculation; alternate AC calculations
  replace rather than stack ("Alternate AC calculations replace rather than
  stack. Use one applicable AC calculation.").  A character wearing body armour
  uses that armour's AC.  A feature that wants a different calculation says so
  itself and adds its own modifier; nothing here guesses at one.
* A character does not *wear* armour that is worse for them than going without
  it (``wearing``, the one decision every reader shares).  Armour that loses to
  the best unarmored calculation is CARRIED: it gives no AC, no Dexterity cap
  and no Strength requirement, and the unarmored calculation is what applies.
  A real player would not put it on, so the character does not either.
* A Shield grants +2 AC to a trained wielder, whichever slot it was stored in.
  The compile_shield_bonus hook seals permission in both the sheet and compiler.
  Whether a fighter still *has* theirs mid-fight is not a compile-time fact:
  ``combat/armour.py`` shield_ac_take_back takes the +2 away through the ``ac`` hook
  when the fight's own state says the shield is no longer in their hands.
* Dexterity is capped by whatever the armour's printed formula caps it at.
* An armour's Strength requirement is a Speed requirement, not an AC one: below
  it the wearer is slowed by 10 feet.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

# The printed AC of a body armour: "12 + Dex modifier (max +2)", "11 + Dex
# modifier", "16".  The catalog spells the cap "+2" and other sources spell it
# "2", so both are read; a formula this cannot read returns None and the caller
# reports it rather than guessing.
_ARMOUR_FORMULA = re.compile(
    r"^\s*(\d+)\s*(?:\+\s*Dex(?:\s*modifier)?(?:\s*\(\s*max\s*\+?\s*(\d+)\s*\))?)?",
    re.I,
)
# "Str 15" on a record, "—" where the armour asks for nothing.
_STRENGTH_REQUIREMENT = re.compile(r"Str(?:ength)?\s+(\d+)", re.I)

# D&D 5.5e: below the requirement, the wearer's Speed is reduced by 10 feet.
STRENGTH_SPEED_PENALTY_FT = 10
# D&D 5.5e: a trained wielder earns +2 AC from one equipped Shield.
SHIELD_AC_BONUS = 2


def is_worn_body_armor(item: dict[str, Any]) -> bool:
    """Classify body armour worn at admission, not accessories or shields."""
    return bool(item.get("worn") and not item.get("shield")
                and (item.get("kind") == "armor" or item.get("category") in ("light", "medium", "heavy"))
                and item.get("category") != "shield")


def wears_body_armor(engine: Any, actor: Any, categories: tuple[str, ...] = ("light", "medium", "heavy", None)) -> bool:
    """Whether this fighter is wearing body armour (of these categories) now, not merely carrying it."""
    from . import carry

    worn = (actor.entity_id, "worn")
    return any(is_worn_body_armor(item) and item.get("category") in categories and carry.item_location(engine, actor, item) == worn
               for item in ((carry.carrying_of(engine, actor.entity_id) or {}).get("items") or ()))


def body_armor_ac(engine: Any, actor: Any) -> int:
    """How much Armor Class the body armour it wears gives it now, over 10 + Dexterity."""
    from .ability_checks import ability_modifier

    if not wears_body_armor(engine, actor):
        return 0
    return max(0, actor.armor_class - compiled_shield_bonus(engine, actor) - 10 - (ability_modifier(actor, "DEX", engine=engine) or 0))


def catalog() -> dict[str, dict[str, Any]]:
    """The pinned mundane equipment catalog, keyed by item id."""
    from factory_authoring.starting_kits import _authorities

    return _authorities()[1]


def _worn_record(kit: dict[str, Any]) -> dict[str, Any] | None:
    """The body armour's catalog/authority record, or None when none is worn.

    A Shield is carried, not worn as body armour, so it is not returned here.
    Treasure chassis wins over a mundane item, matching the rest of compilation.
    """
    armor = kit.get("resolved_treasure_armor")
    if isinstance(armor, dict) and isinstance(armor.get("chassis"), dict):
        category = armor["chassis"].get("armor_category")
        if category and category != "shield":
            from rule_files import rule_json

            from .factory_compiler import TYPED_AUTHORITY
            from .treasure_equipment import item_profile

            profile = item_profile(armor, rule_json(TYPED_AUTHORITY)["mechanics"])
            return {**armor["chassis"], **{key: value for key, value in profile.items() if key in armor["chassis"]}}
    items = catalog()
    for item in kit.get("items") or []:
        record = items.get(item.get("item_id")) if isinstance(item, dict) else None
        category = (record or {}).get("armor_category")
        if category and category != "shield":
            return dict(record)
    return None


def armor_name(record: dict[str, Any] | None) -> str:
    """The armour's own name for a player-facing note ("Lacquered Leather")."""
    return str((record or {}).get("name") or (record or {}).get("item_id") or "this armour").strip()


def wearing(base_ac: int, kit: dict[str, Any], mods: dict[str, int]) -> dict[str, Any] | None:
    """The body armour the character actually puts on, or None when they carry it.

    Armour is worn only when it beats going without it.  ``base_ac`` is the best
    unarmored calculation already chosen for this character; the armour's own AC
    is computed here with the same printed formula and Dexterity cap the fight
    uses.  When the unarmored number is higher, the character carries the armour
    instead, and
    the character is unarmored for every other rule that asks.

    Every reader asks this one question -- ``worn_armor_category``,
    ``strength_requirement``, ``armor_class`` and the sheet's "worn" marker all go
    through here, so the AC number, the Speed penalty and the sheet can never
    disagree about whether the armour is on.
    """
    record = _worn_record(kit)
    if record is None:
        return None
    formula = str(record.get("armor_class") or "")
    worn = _from_formula(formula, int(mods.get("DEX", 0)))
    if worn is None:  # an unreadable formula: wear it, and let armor_class report it
        return record
    # Refinement belongs to this armour's calculation. Include it when deciding
    # whether to wear the chassis; it cannot improve an unarmored calculation.
    treasure = kit.get("resolved_treasure_armor")
    treasure = treasure if isinstance(treasure, dict) else {}
    refinement = _refinement_bonus(kit) if (treasure.get("chassis") or {}).get("armor_category") != "shield" else 0
    return record if worn + refinement >= int(base_ac) else None


def carried_note(base_ac: int, kit: dict[str, Any], mods: dict[str, int]) -> str | None:
    """A plain sentence for the sheet when armour is carried rather than worn.

    "Carrying Lacquered Leather -- your unarmored defense (AC 19) is better than
    wearing it (AC 13)."  Names the armour, both numbers, and what the character
    is doing instead, with no internal ids.
    """
    record = _worn_record(kit)
    if record is None or wearing(base_ac, kit, mods) is not None:
        return None
    worn = _from_formula(str(record.get("armor_class") or ""), int(mods.get("DEX", 0)))
    if worn is None:
        return None
    return (f"Carrying {armor_name(record)} -- your unarmored defense (AC {int(base_ac)}) is better than "
            f"wearing it (AC {int(worn)}), so it gives you no Armor Class and no Armour penalties.")


def worn_armor_category(kit: dict[str, Any], base_ac: int | None = None,
                        mods: dict[str, int] | None = None) -> str | None:
    """The worn body armour's category ("light", "medium", "heavy"), or None.

    With ``base_ac`` and ``mods`` the caller gets the *worn* answer (armour
    carried because it is worse is not worn).  Without them this is the
    "is any body armour in the kit" question, kept for callers that only need
    the category the records carry.
    """
    record = wearing(base_ac, kit, mods) if base_ac is not None and mods is not None else _worn_record(kit)
    category = (record or {}).get("armor_category")
    return str(category) if category else None


def carries_shield(kit: dict[str, Any], owner_items: list[dict[str, Any]] | None = None) -> bool:
    """True when the kit holds a Shield, in either storage slot.

    ``owner_items`` is the owner-granted equipment store, which holds its own
    ``record``/``chassis`` shape.  ``fix/hands`` reads the same rows to decide
    whether a shield takes up a hand; passing them here too is what keeps the
    grip check and the AC number talking about the same shield.
    """
    if any(((row.get("record") or {}).get("chassis") or {}).get("armor_category") == "shield"
           for row in owner_items or [] if isinstance(row, dict)):
        return True
    armor = kit.get("resolved_treasure_armor")
    if isinstance(armor, dict) and (armor.get("chassis") or {}).get("armor_category") == "shield":
        return True
    items = catalog()
    return any(
        isinstance(item, dict)
        and (items.get(item.get("item_id")) or {}).get("armor_category") == "shield"
        for item in kit.get("items") or []
    )


def shield_ac_bonus(kit: dict[str, Any], owner_items: list[dict[str, Any]] | None = None) -> int:
    """The +2 AC a carried Shield gives."""
    return SHIELD_AC_BONUS if carries_shield(kit, owner_items) else 0


# ------------------------------------------------------------------------------------ mid-fight possession
# The Shield's +2 is folded into the compiled Armor Class (the sheet and the fight read that one number), so
# losing the shield mid-fight cannot change the compiled template: it is taken back through the ``ac`` hook.
# The three questions below are the single source for that, and the one place the numbers come from.

#: The condition a broken Shield puts on its owner (``combat/ext/shield_riders.py``, Sacrificial Shield).  Named
#: here so the plug-in that owns the Shield Bonus and the rider that breaks the shield cannot disagree about it.
BROKEN_SHIELD = "condition:typed.shield_broken"


def compiled_shield_bonus(engine: Any, actor: Any) -> int:
    """The Shield Bonus already inside this fighter's compiled AC (0 when they carry no shield).

    Read from the compiled ``shield_ac`` passive row the compiler records, so a fighter compiled before this
    existed, a monster with a stat block, and anyone without a shield all read 0 and are left alone.
    """
    rows = (getattr(engine, "typed_passive_rows", {}) or {}).get(actor.entity_id, []) if actor is not None else []
    return sum(int(row.get("amount") or 0) for row in rows if row.get("block") == "shield_ac")


def shield_item_key(engine: Any, actor: Any) -> str | None:
    """The active Shield's inventory key, or the default owned Shield when none is wielded.

    The compiler marks the shield row of the character's item list (``carrying.items[].shield``).  A fight saved
    before that marker existed has none, so this returns None and the fighter's AC is left exactly as it was.
    With two or more owned shields, shield_training.active_shield selects the wielded one without changing AC,
    possession or individual talent consumers.
    """
    from . import carry

    carrying = carry.carrying_of(engine, actor.entity_id) if actor is not None else None
    items = [item for item in (carrying or {}).get("items") or []
             if isinstance(item, dict) and item.get("shield") and item.get("key")]
    default = str(items[0]["key"]) if items else None
    if default is None and actor is not None:
        # Keep the original identity when all shields were retired: otherwise the
        # legacy "unknown inventory" fallback would restore the compiled bonus.
        original = carry.carried_identity(engine, actor.entity_id)
        default = next((str(item["key"]) for item in (original or {}).get("items") or []
                        if isinstance(item, dict) and item.get("shield") and item.get("key")), None)
    selected = active_shield(default, engine, actor, "shield", items)
    return default if selected is None else selected


def shield_bonus_earning(engine: Any, actor: Any) -> int:
    """The Shield Bonus this fighter is actually earning right now.

    Their compiled bonus unless the fight's own state says otherwise: the shield is marked in their item list and
    that item has left their hands, or the shield is broken.  A fighter whose shield cannot be *identified* --
    no item list at all (a hand-built actor in a test), or a fight saved before the compiler marked it -- keeps
    their bonus unless a persisted broken-shield condition says it was lost.

    Every source that takes the Shield Bonus away -- the shield being dropped, taken, or broken, or a talent that
    denies it -- subtracts from this, so no two of them can take the same +2 twice.
    """
    compiled = compiled_shield_bonus(engine, actor)
    if not compiled or actor is None:
        return 0
    from . import carry

    key = shield_item_key(engine, actor)
    if any(c.condition_id == BROKEN_SHIELD for c in actor.conditions.values()):
        return 0
    if key is None:  # no possession information; the broken condition was still checked above
        return compiled
    if carry.lost_to_another_hand(actor, key):
        return 0
    return compiled


def shield_bonus_lost(engine: Any, actor: Any) -> int:
    """The part of the compiled Shield Bonus the fighter is not earning (0 while they still have their shield)."""
    return max(0, compiled_shield_bonus(engine, actor) - shield_bonus_earning(engine, actor))


ORBITING_CONDITION = "condition:typed.orbiting_shield_disc"


def shield_in_hand(engine: Any, actor: Any) -> bool:
    """Whether the fighter has an unbroken Shield in hand. A recorded possession wins; an unmarked saved bundle keeps its old permission."""
    from . import carry

    if actor is None or any(c.condition_id == BROKEN_SHIELD for c in actor.conditions.values()):
        return False
    key = shield_item_key(engine, actor)
    if key is not None:
        return not carry.lost_to_another_hand(actor, key)
    # Old saved inventories can lack a marker while retaining a compiled Shield bonus.
    # Unknown inventories and that positive legacy evidence keep permission.
    carrying = carry.carrying_of(engine, actor.entity_id)
    return carrying is None or compiled_shield_bonus(engine, actor) > 0


def orbiting(engine: Any, actor: Any) -> bool:
    """Whether the released Shield still exists and orbits its owner."""
    if actor is None or not any(c.condition_id == ORBITING_CONDITION for c in actor.conditions.values()):
        return False
    from .item_uses import is_destroyed

    key = shield_item_key(engine, actor)
    return key is None or not is_destroyed(actor, key=key)


def wielding_a_shield(engine: Any, actor: Any) -> bool:
    """Whether actor counts as wielding a Shield for a talent that references one."""
    if actor is None or not actor.active:
        return False
    from .source_compilation import _traits

    if shield_in_hand(engine, actor) or any(_traits(engine, actor, "weapon_as_shield")):
        return True
    if not orbiting(engine, actor):
        return False
    if any(c.condition_id == BROKEN_SHIELD for c in actor.conditions.values()):
        return False
    key = shield_item_key(engine, actor)
    if key is None:
        return True
    taken = any((c.data or {}).get("item_key") == key and (c.data or {}).get("held_by")
                and (c.data or {}).get("held_by") != actor.entity_id
                for c in actor.conditions.values())
    return not taken


def shield_bonus_held(engine: Any, actor: Any) -> int:
    """The Shield Bonus this fighter is earning right now. An orbiting, usable Shield keeps its compiled bonus."""
    if actor is None:
        return 0
    if shield_in_hand(engine, actor):
        return shield_bonus_earning(engine, actor)
    if orbiting(engine, actor) and wielding_a_shield(engine, actor):
        return compiled_shield_bonus(engine, actor)
    return 0


def shield_ac_take_back(engine: Any, target: Any) -> int | None:
    """The part of the Shield's +2 AC to take back when the fighter no longer has the Shield (dropped, taken, or broken)."""
    if shield_item_key(engine, target) is None:
        return None  # legacy broken shields remain owned by shield_riders
    from .typed_executor import condition_rules

    if any(rule.get("shield_useless") for rule in condition_rules(target)):
        return -compiled_shield_bonus(engine, target) or None
    if orbiting(engine, target) and wielding_a_shield(engine, target):
        return None  # an explicitly orbiting, usable Shield retains its compiled bonus
    return -shield_bonus_lost(engine, target) or None


# The original unarmored calculation, preferred on ties when legacy sheets
# did not record which calculation they chose.
UNARMORED_AC_RULE = {
    "rule_id": "tianxia.core.unarmored_ac.owner_r1",
    "formula": {"formula_id": "table.unarmored_baseline", "root": {"op": "add", "terms": [
        {"op": "constant", "value": 10},
        {"op": "ability_modifier", "ability": "DEX"},
    ]}},
}


def owned_ac_rules(sheet: dict[str, Any], rules: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The statistic rules supplied by the character's acquired Path features."""
    paths = sheet.get("path_and_subpath") or {}
    owned = set(paths.get("path_feature_record_ids") or [])
    owned.update(row.get("feature_id") for row in paths.get("earned_feature_occurrences") or [] if isinstance(row, dict))
    return [rule for rule in rules if rule["feature_id"] in owned]


def legacy_ac_match(sheet: dict[str, Any], ac: Any, mods: dict[str, int],
                    rules: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, int]:
    """Match a published AC using the supplied modifiers; return its rule and folded bonus.

    Admission matches the current sheet; score projection matches with the
    original modifiers before re-evaluating the formula. A mismatch leaves the
    published base opaque. Legacy sheets can fold at most their published
    difference into bonuses from the matched calculation.
    """
    from stage2.formulas import evaluate_formula
    from .sheet_fields import armor_class_basis, published_total

    base, delta = armor_class_basis(ac)
    baseline_context = {"ability_modifiers": {"DEX": int(mods.get("DEX", 0))}}
    if base == evaluate_formula(UNARMORED_AC_RULE["formula"]["root"], baseline_context).value:
        matched = UNARMORED_AC_RULE
    else:
        import path_keys

        context = {"ability_modifiers": mods, "pb": published_total((sheet.get("identity") or {}).get("proficiency_bonus"), default=2),
                   "path_key_abilities": path_keys.recorded_keys(sheet)}
        matched = next((r for r in rules if r["kind"] == "base_ac_calculation"
                        and int(evaluate_formula(r["formula"]["root"], context).value) == base), None)
    chosen = (matched or {}).get("feature_id")
    folded = sum(int(r.get("bonus") or 0) for r in rules if r["kind"] == "ac_bonus"
                 and r.get("requires_base_calculation_feature_id") in (None, chosen)) if isinstance(ac, dict) and "value" in ac else 0
    return matched, min(max(0, delta), folded)


def sheet_ac_bonuses(sheet: dict[str, Any], kit: dict[str, Any], mods: dict[str, int],
                     passives: list[dict[str, Any]]) -> tuple[int, int]:
    """Resolve projected AC bonuses once for factory_compiler and sheet consumers.

    Statistic authority names each source and its required calculation. Those
    sources are awarded here rather than again as combat defense rows. Older
    sheets lacking provenance are resolved against the same sealed authority;
    unrelated bonuses remain intact. Returns (applicable bonus, armour-choice
    basis); calculation-dependent bonuses count when comparing unarmored AC
    with body armour. Saved bundles are never rewritten.
    """
    from pathlib import Path
    from projector.path_feature_statistics import load_path_feature_statistic_formulas
    from .sheet_fields import armor_class_basis, decode

    ac = decode(sheet["ability_scores_and_statistics"].get("armor_class")) or {}
    base, delta = armor_class_basis(ac)
    if not isinstance(ac, dict):
        return 0, base
    rules = load_path_feature_statistic_formulas(Path(__file__).resolve().parents[1])["rules"]
    owned_rules = owned_ac_rules(sheet, rules)
    generation = ac.get("generation")
    if isinstance(generation, dict) and 'calculation_feature_id' in generation:
        chosen = generation.get("calculation_feature_id")
        folded = sum(int(row.get("bonus") or 0) for row in generation.get("always_on_bonuses") or [])
    else:
        matched, folded = legacy_ac_match(sheet, ac, mods, owned_rules)
        chosen = (matched or {}).get("feature_id")
    sources = {r["feature_id"] for r in rules if r["kind"] == "ac_bonus"}
    passives[:] = [row for row in passives if not (row.get("feature_id") in sources and row.get("block") == "defense" and row.get("kind") == "ac")]
    eligible = [r for r in owned_rules if r['kind'] == 'ac_bonus'
                and r.get('requires_base_calculation_feature_id') in (None, chosen)]
    choice_base = base + sum(int(r.get('bonus') or 0) for r in eligible if r.get('requires_base_calculation_feature_id'))
    worn = wearing(choice_base, kit, mods) is not None
    applicable = sum(int(r.get("bonus") or 0) for r in owned_rules if r["kind"] == "ac_bonus"
                     and (not r.get("requires_base_calculation_feature_id") or
                          (not worn and r["requires_base_calculation_feature_id"] == chosen)))
    return delta - folded + applicable, choice_base


def _refinement_bonus(kit: dict[str, Any]) -> int:
    armor = kit.get("resolved_treasure_armor")
    return int(armor.get("refinement_bonus") or 0) if isinstance(armor, dict) else 0


def _from_formula(formula: str, dex: int) -> int | None:
    match = _ARMOUR_FORMULA.match(str(formula or ""))
    if not match:
        return None
    if not re.search(r"\bdex\b", formula, re.I):
        return int(match.group(1))
    value = int(match.group(1)) + dex
    return min(value, int(match.group(1)) + int(match.group(2))) if match.group(2) else value


def alternate_ac_calculations(passives: Iterable[dict[str, Any]] | None, mods: dict[str, int]) -> list[int]:
    """The Armor Class calculations a character's compiled "defense" rows offer besides the sheet's own.

    A feature that prints "while you are wearing no armor and not using a shield, your Armor Class equals
    10 + your Dexterity modifier + ..." states an alternate calculation, not a bonus: owner amendment R1
    ("Alternate AC calculations replace rather than stack. Use one applicable AC calculation."), so it
    must not be added to whatever calculation the sheet already chose. Each such row carries the constant
    it starts from (``ac_base``), the ability modifier it reads (``ac_ability``) and the number its own
    feature adds (``amount``, already resolved from "pb"/"key_mod" at compile time); this returns those as
    whole numbers for :func:`armor_class` to choose between. Rows of every other kind -- including an
    ordinary "ac" bonus row -- are ignored, so a character without such a feature gets an empty list and
    nothing changes.
    """
    out: list[int] = []
    for row in passives or ():
        if str(row.get("kind")) != "ac_calculation":
            continue
        out.append(int(row.get("ac_base") or 0) + int(mods.get(str(row.get("ac_ability") or "DEX").upper(), 0))
                   + int(row.get("amount") or 0))
    return out


def armor_class(base_ac: int, kit: dict[str, Any], mods: dict[str, int], *,
                owner_items: list[dict[str, Any]] | None = None,
                always_on: int = 0,
                choice_ac: int | None = None,
                calculations: Iterable[int] | None = None,
                diagnostics: list[str] | None = None,
                breakdown: list[dict[str, Any]] | None = None,
                shield_override: int | None = None,
                magic_bonuses: dict[str, int] | None = None) -> int:
    """The character's Armor Class: the one computation, read by the sheet and the fight.

    ``base_ac`` is the unarmored calculation already chosen for the character
    (10 + Dexterity, or a Path's own alternate calculation).  Worn body armour
    *replaces* it rather than competing with it; a carried Shield adds its +2 on
    top of whichever calculation applied.  A treasure chassis's Refinement
    Bonus applies to body armour only while worn, and to a carried Shield.

    ``calculations`` are further whole Armor Class calculations this character
    qualifies for while unarmored -- a feature printing "your Armor Class equals
    10 + your Dexterity modifier + ..." -- from
    :func:`alternate_ac_calculations`.  One applicable calculation is used and the
    alternates replace rather than stack (owner amendment R1), so the highest of
    the sheet's own calculation and these applies; an explicit bonus
    (``always_on``) still applies after the calculation is chosen.  Worn body
    armour replaces them all, exactly as it replaces the unarmored calculation.

    ``magic_bonuses`` optionally receives the included numeric magical bonus by
    body/shield slot. The compiler seals this for temporary enhancement and
    suppression; combat mechanics never parse the display breakdown.
    ``always_on`` contains bonuses applicable to the selected calculation.
    ``choice_ac`` includes calculation-dependent bonuses when deciding whether
    body armour is better; those bonuses must not be carried over to worn armour.
    The compiler resolves source provenance with ``sheet_ac_bonuses`` first.
    """
    # Optional display seam for every armor calculation: report the terms from
    # this computation, without changing its result or writing to fight state.
    alternates = [int(value) for value in calculations or ()]
    value = int(base_ac)
    unarmored = max([value, *alternates])
    # Worn armour replaces the unarmored calculation, so an alternate calculation counts when the character
    # decides what to wear; without one this is the same comparison the sheet and the compiler have always made.
    record = wearing(unarmored if choice_ac is None else max([int(choice_ac), *alternates]), kit, mods)
    if record is not None:
        formula = str(record.get("armor_class") or "")
        worn = _from_formula(formula, int(mods.get("DEX", 0)))
        if worn is None:
            if diagnostics is not None:
                diagnostics.append(f"Armour AC formula not read: {formula}")
        else:
            value = worn
    elif alternates:
        value = unarmored
    treasure = kit.get("resolved_treasure_armor")
    treasure = treasure if isinstance(treasure, dict) else {}
    refined_shield = (treasure.get("chassis") or {}).get("armor_category") == "shield"
    refinement = _refinement_bonus(kit) if record is not None or refined_shield else 0
    if magic_bonuses is not None and refinement:
        magic_bonuses["shield" if refined_shield else "body"] = refinement
    shield = shield_ac_bonus(kit, owner_items) if shield_override is None else shield_override
    if breakdown is not None:
        # Split only the formula this calculation successfully read. The Dex
        # contribution is the evaluated value minus its printed constant, so
        # display code does not implement a second cap/bonus calculation.
        printed = _ARMOUR_FORMULA.match(formula) if record is not None and worn is not None else None
        if printed is not None:
            constant = int(printed.group(1))
            breakdown.append({"source": armor_name(record), "value": constant})
            if "dex" in formula.lower():
                cap = f" (armor caps the bonus at +{printed.group(2)})" if printed.group(2) else ""
                breakdown.append({"source": f"Dexterity modifier{cap}", "value": value - constant})
        else:
            breakdown.append({"source": "unarmored calculation", "value": value})
        for source, bonus in (("standing bonuses", int(always_on)), ("armor refinement", refinement), ("shield", shield)):
            if bonus:
                breakdown.append({"source": source, "value": bonus})
    return value + int(always_on) + refinement + shield


def strength_requirement(kit: dict[str, Any], base_ac: int | None = None,
                         mods: dict[str, int] | None = None) -> int | None:
    """The worn armour's printed Strength requirement as a score, or None.

    Armour carried rather than worn asks for nothing: "no Armour penalties
    apply" includes the Strength requirement that costs Speed.
    """
    record = wearing(base_ac, kit, mods) if base_ac is not None and mods is not None else _worn_record(kit)
    match = _STRENGTH_REQUIREMENT.search(str((record or {}).get("strength") or ""))
    return int(match.group(1)) if match else None


def speed_penalty_ft(kit: dict[str, Any], strength_score: int, base_ac: int | None = None,
                     mods: dict[str, int] | None = None) -> int:
    """Walking Speed lost to the worn armour's Strength requirement (10 ft, 2024).

    Returns 0 when nothing worn has a requirement, when the wearer meets it, or
    when the armour is carried rather than worn.
    """
    required = strength_requirement(kit, base_ac, mods)
    if required is None:
        return 0
    return STRENGTH_SPEED_PENALTY_FT if int(strength_score) < required else 0


# ------------------------------------------------------------------------------ the character sheet
# ``sheet_facts`` is the one place the owner-facing sheet asks what armour this character fights in, so the
# sheet and the fight cannot disagree (the contract at the top of this module).  It calls the same public
# functions the compiler calls, in the same order, and adds no arithmetic of its own.


def _published_base_speed(sheet: dict[str, Any]) -> int:
    """The walking Speed a sheet publishes before any Armour penalty, as the compiler reads it."""
    speed = (sheet.get("ability_scores_and_statistics") or {}).get("speed") or {}
    try:
        return int(speed.get("walking_ft") or 30)
    except (TypeError, ValueError):
        return 30


def sheet_facts(sheet: dict[str, Any], kit: dict[str, Any]) -> dict[str, Any]:
    """The Armor Class and Speed this character actually fights with, read the way the fight reads them.

    Who uses this: ``character_sheet/service.py``, building the owner-facing sheet.  The sheet used to
    publish only the unarmored calculation and the unpenalized Speed, so a character who put on heavy
    armour saw a number the table never used (AUDIT9b NEW-1 and NEW-2).  This is the same call sequence
    ``combat.factory_compiler`` runs -- ``sheet_ac_bonuses`` resolves the AC bonuses, ``armor_class``
    applies worn armour, the Refinement Bonus and the Shield, ``speed_penalty_ft`` applies the Strength
    requirement -- so there is one derivation, not two.

    ``sheet`` is the published owner sheet, which is also the document the compiler reads, so the
    provenance, path features and ability scores read here are the ones the fight uses.  Returns:

    * ``armor_class`` -- the Armor Class the fight rolls against.
    * ``speed_ft`` -- the walking Speed the fight moves on.
    * ``unarmored`` -- the Armor Class this character would have with no body armour and no Shield.
    * ``worn`` / ``armor_name`` -- what the character has on, and what they are called.
    * ``armor_note`` / ``speed_note`` -- one plain sentence each for a player who knows only basic D&D.

    The two published numbers the compiler reads back (``armor_class.base_value``/``value`` and
    ``speed.walking_ft``) are deliberately NOT returned: the sheet publishes the derived values beside
    them rather than over them, because the compiler subtracts the Speed penalty and recovers the
    unarmored AC basis from those fields on the next compile.

    Inert for a character wearing nothing: the Armor Class is the sheet's own calculation, the Speed is
    unchanged, and no note is produced.
    """
    stats = sheet.get("ability_scores_and_statistics") or {}
    ac = stats.get("armor_class") or {}
    base_ac = int(ac.get("base_value") or ac.get("value") or 10)
    from .ability_scores import ability_modifiers, base_scores

    mods = ability_modifiers(sheet)
    always_on, choice_ac = sheet_ac_bonuses(sheet, kit, mods, [])
    shield_bonus = shield_ac_bonus(kit)
    trained = training_bonus(shield_bonus,
        {'owner_sheet': sheet, 'owned_ids': None, 'kit': kit, 'owner_items': []})
    if trained is not None:
        shield_bonus = trained
    if type(shield_bonus) is not int or shield_bonus < 0:
        raise ValueError('compile_shield_bonus requires a nonnegative integer')
    value = armor_class(base_ac, kit, mods, always_on=always_on, choice_ac=choice_ac,
                        shield_override=shield_bonus)

    # The unarmored alternative a player is actually comparing against ("is the armour worth it?"). It is
    # the same two calls with an empty kit, not a second formula: no body armour, no Shield, no
    # Refinement Bonus, and the calculation-dependent AC bonuses that only apply while unarmored do.
    # ``armor_class.base_value`` cannot stand in for this -- it is the chosen calculation *before* the
    # standing bonuses are folded into ``value``, so a character with base 17 and active 18 is not
    # "unarmored 17".
    bare_always_on, bare_choice = sheet_ac_bonuses(sheet, {}, mods, [])
    unarmored = armor_class(base_ac, {}, mods, always_on=bare_always_on, choice_ac=bare_choice)

    base_speed = _published_base_speed(sheet)
    strength_score = base_scores(sheet).get("STR", 10)
    required = strength_requirement(kit, choice_ac, mods)
    penalty = speed_penalty_ft(kit, strength_score, choice_ac, mods)
    speed = max(0, base_speed - penalty)

    record = wearing(choice_ac, kit, mods)
    name = armor_name(record) if record is not None else None
    worn_ac = None
    if record is not None:
        parsed = _from_formula(str(record.get("armor_class") or ""), int(mods.get("DEX", 0)))
        worn_ac = int(parsed) if parsed is not None else None

    shield = carries_shield(kit)
    shield_part = f" and a Shield (+{shield_bonus})" if shield else ""
    if record is not None:
        printed = f" (Armor Class {worn_ac})" if worn_ac is not None else ""
        armor_note = f"Wearing {name}{printed}{shield_part} gives an Armor Class of {value}."
    else:
        armor_note = carried_note(choice_ac, kit, mods)
        if armor_note is None and shield:
            armor_note = (f"Not wearing body armour, so your unarmored Armor Class of {base_ac} applies"
                          f"{shield_part}: {value}.")

    speed_note = None
    if penalty and required is not None:
        speed_note = (f"{name} needs Strength {required} to wear and this character has {strength_score}, "
                      f"so it costs {penalty} ft of walking Speed: {speed} ft instead of {base_speed} ft.")
    return {
        "armor_class": value,
        "speed_ft": speed,
        "unarmored": unarmored,
        "worn": record is not None,
        "armor_name": name,
        "armor_note": armor_note,
        "speed_note": speed_note,
    }


__all__ = [
    "BROKEN_SHIELD",
    "SHIELD_AC_BONUS",
    "STRENGTH_SPEED_PENALTY_FT",
    "armor_class",
    "armor_name",
    "alternate_ac_calculations",
    "carried_note",
    "carries_shield",
    "catalog",
    "compiled_shield_bonus",
    "shield_ac_bonus",
    "shield_bonus_earning",
    "shield_bonus_lost",
    "shield_item_key",
    "sheet_facts",
    "speed_penalty_ft",
    "strength_requirement",
    "wearing",
    "wears_body_armor",
    "worn_armor_category",
]

# --- Folded from combat.ext.shield_training (ENGINEIN2D).
# Shield Training's permission and Utilize actions, using ordinary item
# locations. One equipped Shield occupies one free hand and adds its compiled
# bonus; doffing keeps it carried, so it can be donned again.

TRAINING = 'SHIELD_BASE_SHIELD_TRAINING'
ASPECT = 'tianxia.aspect.shield'
#: The mundane proficiency grant printed elsewhere in the same book -- "Shield Training ... You gain shield
#: proficiency". A wielder who owns it has Shield training by the same printed sentence.
PROFICIENCY = 'tianxia.talent.equipment.proficiencies_mobility#shield_training'
LOCATION = 'condition:typed.shield_equipped'


def trained(info):
    sheet = info['owner_sheet']
    block = sheet.get('aspects_and_talents') or {}
    ids = set(info.get('owned_ids') or ())
    ids.update(block.get('automatic_aspect_component_record_ids') or ())
    ids.update(block.get('learned_talent_record_ids') or ())
    if TRAINING in ids or PROFICIENCY in ids or ASPECT in ids or ASPECT in (block.get('aspect_record_ids') or ()):
        return True
    # Other printed proficiency grants are explicit sheet facts, never inferred
    # from carrying a Shield or from a creature's display name.
    proficiency = sheet.get('proficiencies') or {}
    return any(str(value).strip().lower() in {'shield', 'shields'}
               for value in (proficiency.get('armor') or [])) if isinstance(proficiency, dict) else False


def training_bonus(bonus, info):
    return bonus if trained(info) else 0


def utilize_actions(bundle, info):
    """Publish after inventory keys exist; the earlier compile_actions context has no carrying data."""
    import hashlib
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    items = [item for item in (bundle.get('carrying') or {}).get('items', []) if item.get('shield')]
    if not items:
        return None
    short = hashlib.sha256(info['actor_id'].encode('utf-8')).hexdigest()[:10]
    actions = [ActionDefinition(source_definition_id=f"action:typed.{short}.shield.{mode}" +
                             (f'.{index}' if len(items) > 1 else ''),
        display_name=f'{"Don" if mode == "don" else "Doff"} ' +
                     (f"{item['name']} {index + 1}" if len(items) > 1 else 'Shield') + ' (Utilize Action)',
        owner_id=info['actor_id'], economy=EconomyKind.ACTION, resolution_kind='TYPED', target_kind='SELF',
        parameters={'expected_damage': 0, 'ai_state_transition': True, 'typed': {
            'source': TRAINING, 'numbers': info['numbers'], 'duration': {'kind': 'instant'},
            'riders': [], 'effects': [{'type': 'shield_equip', 'mode': mode, 'item_key': item['key']}]}})
        for index, item in enumerate(items) for mode in ('don', 'doff')]
    template = bundle['actor_template']
    owned = set(template['action_ids'])
    ordinary = [row for row in bundle['action_catalog'] if row['source_definition_id'] in owned]
    reactions = [row for row in bundle['action_catalog'] if row['source_definition_id'] not in owned]
    ordinary.extend(action.model_dump(mode='json') for action in actions)
    ordinary.sort(key=lambda row: row['source_definition_id'])
    return {**bundle, 'action_catalog': [*ordinary, *reactions],
            'actor_template': {**template, 'action_ids': [row['source_definition_id'] for row in ordinary]}}


def active_shield(default, engine, actor, category, items):
    """Shared identity for AC and Shield talents; carrying a spare is not wielding it."""
    if category != 'shield' or actor is None or len(items) < 2:
        return None
    from . import carry
    return next((str(item['key']) for item in items
                 if carry.holds(engine, actor, item['key'])
                 and not carry.lost_to_another_hand(actor, item['key'])), default)


def carry_spare_shields(engine):
    """One default wielded Shield; spare owned Shields remain carried, with their weight intact."""
    from . import carry
    for actor in engine.state.actors.values():
        items = [item for item in (carry.carrying_of(engine, actor.entity_id) or {}).get('items', [])
                 if item.get('shield')]
        for item in items[1:]:
            # Explicit scene locations already say whether an item is carried or wielded.
            if (carry.owned_item_location(actor, item['key']) is None
                    and not carry.lost_to_another_hand(actor, item['key'])):
                engine._apply_condition(actor, LOCATION, TRAINING, actor.entity_id, expires_on='UNTIL_REMOVED',
                    data={'item_key': item['key'], 'item_name': item['name'], 'held_by': actor.entity_id,
                          'object_location': 'carried', 'label': 'Spare Shield carried (no Shield Bonus)'})


def recovered_shield_is_carried(ctx):
    """Ordinary pickup restores carrying, not a free Utilize Action.

    Printed Shield talents recover through their own effects, so their explicit
    faster-equip permissions do not enter this ordinary pickup path.
    """
    from . import carry
    items = [item for item in (carry.carrying_of(ctx.engine, ctx.actor.entity_id) or {}).get('items', [])
             if item.get('shield')]
    names = {item['key']: item['name'] for item in items}
    for row in ctx.typed.get('effects') or []:
        key = row.get('item')
        if row.get('type') != 'pickup_item' or key not in names or not carry.holds(ctx.engine, ctx.actor, key):
            continue
        carry.clear_owned_item_location(ctx.engine, ctx.actor, key, ctx.source)
        ctx.engine._apply_condition(ctx.actor, LOCATION, ctx.source, ctx.actor.entity_id,
            expires_on='UNTIL_REMOVED', data={'item_key': key, 'item_name': names[key], 'held_by': ctx.actor.entity_id,
                'object_location': 'carried', 'label': 'Recovered Shield carried (use an Action to don it)'})


def equipment_mode(action):
    if action is None:
        return None
    effects = (action.parameters.get('typed') or {}).get('effects') or []
    return next((row['mode'] for row in effects if row.get('type') == 'shield_equip'), None)


def equip_allowed(engine, actor, candidate, action):
    mode = equipment_mode(action)
    if mode is None:
        return None
    row = next(row for row in action.parameters['typed']['effects'] if row.get('type') == 'shield_equip')
    return can_equip(engine, actor, row.get('item_key') or shield_item_key(engine, actor), mode)


def can_equip(engine, actor, key, mode):
    """Whether this Shield can be put on ("don") or off ("doff") now."""
    from . import carry
    if key is None or not carry.holds(engine, actor, key) or orbiting(engine, actor):
        return False
    equipped = not carry.lost_to_another_hand(actor, key)
    active = shield_item_key(engine, actor)
    another_wielded = active != key and active is not None and not carry.lost_to_another_hand(actor, active)
    return equipped if mode == 'doff' else not equipped and not another_wielded and bool(carry.free_hands(engine, actor))


def equip(ctx, row):
    engine, actor = ctx.engine, ctx.actor
    if equip_allowed(engine, actor, None, ctx.action) is True:
        place_shield(engine, actor, row.get('item_key') or shield_item_key(engine, actor), row['mode'], ctx.source)


def place_shield(engine, actor, key, mode, source):
    from . import carry
    location = 'carried' if mode == 'doff' else 'hand:' + carry.free_hands(engine, actor)[0]
    carry.clear_owned_item_location(engine, actor, key, source)
    engine._apply_condition(actor, LOCATION, source, actor.entity_id, expires_on='UNTIL_REMOVED',
        data={'item_key': key, 'item_name': 'Shield', 'held_by': actor.entity_id, 'object_location': location,
              'label': 'Shield equipped' if mode == 'don' else 'Shield carried (no Shield Bonus)'})


# ---- folded from combat/ext/guard_broken.py ----
from typing import Any


CONDITION = "condition:typed.guard_broken"
CURRENT = "_guard_attack"


def break_guard(ctx: Any, row: dict[str, Any]) -> None:
    """``lends_guard_break`` (rule on the user, naming the ability): the user may open the guard for the next attack of one
    ally instead of its own, after a made save only until the turn ends."""
    from .save_context import pick
    from .typed_executor import _default_subject, condition_rules, effect_expiry

    if any(rule.get("lends_guard_break") == row.get("source_modifier") for rule in condition_rules(ctx.actor) if rule.get("lends_guard_break")):
        allies = {one.entity_id: one.display_name for one in ctx.engine.state.actors.values()
                  if one.active and one.team_id == ctx.actor.team_id and one is not ctx.actor}
        chosen = pick(ctx.engine, ctx.actor, "guard_for", row.get("label") or "Shield moved aside", list(allies), labels=allies,
                      subject=ctx.target, automatic=False, choose="One ally may make use of it instead of you.") if allies else []
        if chosen:
            row = {**row, "beneficiary_id": chosen[0], "next": True, "axe": False, "by": allies[chosen[0]],
                   **({"duration": "until_end_of_turn"} if row.get("next") else {})}
    parts = " and ".join(name for name, on in (("Shield AC", row.get("shield", True)), ("cover", row.get("cover"))) if on)
    for subject in _default_subject(ctx, row, harmful=True):
        if subject.active:
            profile = dict(row)
            beneficiary = ctx.engine.state.actors.get(str(profile.get("beneficiary_id") or ""))
            ctx.engine._apply_condition(
                subject, CONDITION, ctx.source, ctx.actor.entity_id,
                expires_on=profile.get("expires_on") or effect_expiry(ctx, row, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN",
                data={"shield": bool(profile.get("shield", True)), "cover": bool(profile.get("cover")), "next": bool(profile.get("next")),
                      "axe": bool(profile.get("axe")), "by": profile.get("by") or "source",
                      **({"beneficiary_id": beneficiary.entity_id} if beneficiary else {}),
                      "label": profile.get("label") or f"Loses {parts} against {'the next ' if profile.get('next') else ''}{'axe ' if profile.get('axe') else ''}attack"
                               f"{'s' if not profile.get('next') else ''}{' by ' + ctx.actor.display_name if (profile.get('by') or 'source') == 'source' else ''}"})


def _applies(held: Any, attack: dict[str, Any]) -> bool:
    data = held.data or {}
    if held.condition_id != CONDITION:
        return False
    if data.get("beneficiary_id"):
        return data["beneficiary_id"] == attack["attacker"] and not (data.get("axe") and not attack["axe"])
    if (data.get("by") or "source") == "source" and held.source_actor_id != attack["attacker"]:
        return False
    return not (data.get("axe") and not attack["axe"])


def note_attack(engine: Any, attacker: Any, defender: Any, intent: Any, context: dict[str, Any]) -> None:
    from .typed_executor import Context
    from .weapon_delivery import weapon_has_family

    action = engine.action_catalog.get(str(context.get("source_id") or ""))
    typed = ((action.parameters or {}).get("typed") or {}) if action is not None else {}
    engine.__dict__[CURRENT] = {"attacker": attacker.entity_id, "target": defender.entity_id, "ranged": typed.get("range_ft") is not None,
                                "axe": action is not None and any(c.condition_id == CONDITION and (c.data or {}).get('axe')
                                    for c in defender.conditions.values()) and weapon_has_family(
                                        Context(engine, attacker, action, intent, typed, [defender]), 'axe')}
    return None


def guard_broken_armor_class(engine: Any, target: Any) -> int | None:
    attack = engine.__dict__.get(CURRENT)
    if not attack or attack["target"] != target.entity_id:
        return None

    total = 0
    lost_shield = lost_cover = False
    for held in target.conditions.values():
        if not _applies(held, attack):
            continue
        if (held.data or {}).get("shield") and not lost_shield:
            lost_shield = True
            # Only the Shield Bonus the fighter is still earning: a shield already dropped or broken has been taken
            # off by combat/py shield_ac_take_back, and taking it twice would be a second -2.
            total -= shield_bonus_earning(engine, target)
        if (held.data or {}).get("cover") and attack["ranged"] and not lost_cover:
            lost_cover = True
            attacker = engine.state.actors.get(attack["attacker"])
            if attacker is not None:
                total -= int(engine._cover_bonus_actor_to_actor(attacker, target) or 0)
    return total or None


def spend(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != "ATTACK_ROLLED":
        return
    attack = engine.__dict__.pop(CURRENT, None)
    target = engine.state.actors.get(attack["target"]) if attack else None
    if target is None:
        return
    for instance_id, held in list(target.conditions.items()):
        if held.condition_id == CONDITION and (held.data or {}).get("next") and _applies(held, attack):
            # Only that instance: another creature's "next attack" break on the same target is a different one, and _remove_condition
            # takes every instance of the condition id.
            del target.conditions[instance_id]
            engine._append_event("CONDITION_REMOVED", "system:guard_broken.consumed", actor_id=held.source_actor_id,
                                 target_ids=(target.entity_id,), payload={"condition_id": CONDITION, "instance_id": instance_id})
