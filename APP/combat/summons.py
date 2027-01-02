"""Summoned creatures and companions.

Which ability brings which creature, and every creature's numbers, are in the owner-editable
``combat/rules/summons.json``.  A summoner's compiled bundle (combat/factory_compiler.py) carries its creatures: each is
a fighter of its own -- template, actions, opportunity attack, damage and condition immunities -- on the summoner's
side.  None is a primary combatant, so a side still loses when its characters fall, and each takes its turn right
after its summoner's.  A creature present from the start (a ritual that lasts until destroyed, a manifested spirit, a
tamed beast) is on the map when the fight begins; one an ability calls (the Painted Beast, the Ghost Lantern) waits
off the map until that ability is used, and a Concentration summon leaves when the Concentration ends.  A commanded
creature takes one action from its stat block that round; an uncommanded one takes the Dodge action and its turn
passes by itself.  A destroyed creature leaves the map.
"""

from __future__ import annotations

import json
import copy
import re
from pathlib import Path
from typing import Any

from rule_files import rule_json
from .gate2_runtime_models import ActionDefinition, ActorState, ActorTemplate, EconomyKind, Position
from .reaction_plan import mark
from .body_variants import REACH
from .needle import incapacitated
from .creature_types import from_record as printed_creature_types

RULES_PATH = Path(__file__).resolve().parent / "rules" / "summons.json"
ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")
COMMAND_SOURCE = "system:combat.summon_default"


def rules() -> dict[str, Any]:
    return rule_json(RULES_PATH)


def _value(formula: Any, names: dict[str, int]) -> int:
    """A number or a formula of pb, cl, key, atk, dc and the summoner's ability modifiers str..cha ("12+pb", "5*cl+key"),
    or a list of [from this CL, value] rows, lowest CL first."""
    if isinstance(formula, list):
        formula = [value for level, value in formula if names["cl"] >= level][-1]
    if isinstance(formula, (int, float)):
        return int(formula)
    text = str(formula or "0").replace(" ", "")
    if not re.fullmatch(r"[0-9a-z+\-*()]+", text):
        raise ValueError(f"SUMMON_FORMULA_INVALID:{formula}")
    return int(eval(text, {"__builtins__": {}}, dict(names)))  # noqa: S307 -- digits, + - * ( ) and the names above only


def _dice(text: str) -> tuple[int, int]:
    count, _, sides = str(text).lower().partition("d")
    return int(count), int(sides)


def _mod(score: int) -> int:
    return (int(score) - 10) // 2


def _tamer(ids: list[str], mechanics: dict[str, Any], names: list[str]) -> bool:
    wanted = {name.lower() for name in names}
    return any(str((mechanics.get(key) or {}).get("name") or "").lower() in wanted for key in ids)


def _creature_bundle(*, owner_id: str, short: str, entity_id: str, group: str, creature: dict[str, Any], source_id: str,
                     source: dict[str, Any], names: dict[str, int], cl: int, pb: int, extra: list[dict[str, Any]],
                     table: dict[str, Any], owned: set[str], owner_saves: dict[str, int] | None = None, reactions_on: str = "auto") -> dict[str, Any]:
    scores = {ability: int((creature.get("scores") or {}).get(ability, 10)) for ability in ABILITIES}
    if creature.get("bonded"):  # Ability Score Growth of a Bonded Companion at CL 5, 10, 15 and 20
        for _ in range(min(4, cl // 5)):
            stat = "STR" if scores["STR"] < 20 else "CON"
            scores[stat] = min(20, scores[stat] + 2)
    for row in extra:
        for ability in row.get("raised_scores", ()):
            scores[ability] = min(20, scores[ability] + row["score_bonus"])
    mods = {ability: _mod(score) for ability, score in scores.items()}
    names = {**names, **{f"c{ability.lower()}": value for ability, value in mods.items()}}
    # "owner": its summoner's own AC, which factory_compiler fills in once that is worked out.
    ac = 10 if creature["ac"] == "owner" else _value(source.get("ac", creature["ac"]), names) + sum(int(row.get("ac") or 0) for row in extra)  # a source's own "ac" wins
    hp = max(1, _value(creature["hp"], names) + sum(_value(row.get("hp") or 0, names) for row in extra))
    tag = f"{short}.summon.{entity_id.rsplit('.summon.', 1)[-1]}"
    actions: list[ActionDefinition] = []
    # An improvement may add attacks the base creature lacks ("Animated Shadow: the lurk can
    # make 1 weapon attack"); base attacks keep their slots, improvement attacks follow.
    attack_rows = list(creature.get("attacks") or []) + [row for extra_row in extra for row in extra_row.get("attacks") or []]
    for index, attack in enumerate(attack_rows):
        dice = attack["dice"]
        if dice == "companion":  # the Bonded Companion chassis: 1d8 / 2d8 / 3d8 / 4d8 by Realm (CL 1 / 5 / 10 / 15)
            dice = next(value for level, value in sorted(((int(k), v) for k, v in table.items()), reverse=True) if cl >= level)
        elif attack.get("dice_by_cl"):  # "`3d8` CL 15" (Paper Bite): the dice of the highest CL reached
            dice = next(value for level, value in sorted(((int(k), v) for k, v in attack["dice_by_cl"].items()), reverse=True) if cl >= level)
        count, sides = _dice(dice)
        bonus = _value(attack.get("bonus") or 0, names)
        on_hit: list[dict[str, Any]] = [{"type": "damage", "weapon_damage": True}]
        for row in extra:
            if row.get("extra_damage"):
                extra_count, extra_sides = _dice(row["extra_damage"]["dice"])
                on_hit.append({"type": "damage", "dice": {"count": extra_count, "sides": extra_sides},
                               "damage_types": [row["extra_damage"]["damage_type"].lower()], "evidence": row.get("evidence", "")})
        # Explicit creature-owned hit effects; never infer mechanics from names.
        # ``at_cl``: [first, last] level of its summoner at which the effect is there.
        on_hit.extend(json.loads(json.dumps([row for row in attack.get("on_hit_effects") or [] if "at_cl" not in row or row["at_cl"][0] <= cl <= row["at_cl"][1]])))
        save = attack.get("on_hit_save")
        if save:
            on_hit.append({"type": "save", "ability": save["ability"], "on_fail": [{"type": "condition", "condition": save["condition"],
                                                                                    "applies_to": "target"}], "on_success": []})
        kinds = [str(kind).upper() for kind in attack.get("damage_types") or [attack["damage_type"]]]  # "Slashing or Force": whichever lands hardest
        numbers = {"pb": pb, "cl": cl, "key_mod": names["key"], "attack_bonus": _value(attack["attack_bonus"], names),
                   "save_dc": _value((save or {}).get("dc") or attack.get("save_dc") or 8 + pb, names)}
        strikes = max((n for level, n in (attack.get("count_by_cl") or {}).items() if cl >= int(level)), default=1)
        typed = {"effects": [{"type": "attack", "attack_kind": "natural", "count": strikes, "on_hit": on_hit, "on_miss": []}],
                 "numbers": numbers, "weapon": {"ability_modifier": bonus, "damage": {"count": count, "sides": sides, "modifier": bonus},
                                                 "damage_type": kinds[0], "damage_types": kinds},
                 "duration": {"kind": "instant"}, "range_ft": None, "source": source_id}
        expected = (count * (sides + 1) // 2 + bonus) * strikes
        for improvement in extra:
            if origin := improvement.get("origin_choice"):
                typed["effects"].append({"type": "origin_choice", "by": owner_id, **origin})
            if state := improvement.get("owner_numbers"):
                typed["owner_numbers"] = {"while": state, "attack_bonus": names["atk"], "save_dc": names["dc"]}
        if source.get("replace_first"):
            typed["effects"][0]["replace_first"] = source["replace_first"]
        parameters: dict[str, Any] = {"typed": typed, "expected_damage": expected}
        if attack.get("requires_command"):
            # An improvement attack its owner must command this round (Animated Shadow: the lurk's strike
            # is made "on your Bonus Action"): combat/action_legality withholds it until the command lands.
            parameters["summon_requires_command"] = str(attack["requires_command"])
        if attack.get("requires_state"):  # only while it is in that state ("becomes Large with a reach of 10 feet")
            parameters["requires_condition"] = "condition:typed.state." + attack["requires_state"]
        actions.append(ActionDefinition(source_definition_id=f"action:typed.{tag}.attack{index}", display_name=attack["name"], owner_id=entity_id,
                                        economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                                        range_ft=int(attack.get("range_ft") or attack.get("reach_ft") or 5), parameters=parameters))
    for special in (special for row in (creature, *extra) for special in row.get("specials") or []):
        # An action of the creature's own that is not an attack (the Crane's Painted Passage):
        # for a player's menu, the built-in AI does not use it.
        actions.append(ActionDefinition(
            source_definition_id=f"action:typed.{tag}.{special['id']}", display_name=special["name"], owner_id=entity_id,
            economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind=special.get("target_kind") or "SELF",
            range_ft=special.get("range_ft"),
            parameters={"typed": {**({"area": special["area"]} if special.get("area") else {}), "effects": json.loads(json.dumps(special.get("effects") or [special["effect"]])),
                                  "numbers": {"pb": pb, "cl": cl, "key_mod": names["key"],
                                              **{key: _value(value, names) for key, value in (special.get("numbers") or {}).items()}}, "weapon": None,
                                  "duration": {"kind": "instant"}, "range_ft": special.get("range_ft"), "source": source_id},
                        "expected_damage": 0, "player_only": True, **dict(special.get("parameters") or {})}))
    reactions = []
    guard = next((row["guard"] for row in extra if row.get("guard")), None)
    if guard:
        # Deathless Guard: "A Corpse Servant you command may take the Guard action. Until the start of your next turn, when a
        # creature within 5 feet of the servant is hit by an attack, the servant may use its Reaction to reduce the damage".
        guard_dice = next(value for level, value in sorted(((int(k), v) for k, v in guard["dice_by_cl"].items()), reverse=True) if cl >= level)
        guard_count, guard_sides = _dice(guard_dice)
        actions.append(ActionDefinition(
            source_definition_id=f"action:typed.{tag}.guard", display_name="Guard", owner_id=entity_id, economy=EconomyKind.ACTION,
            resolution_kind="TYPED", target_kind="SELF", range_ft=None,
            parameters={"typed": {"effects": [{"type": "condition", "condition": "guarding", "applies_to": "self",
                                               "expires_on": "START_OF_SELF_NEXT_TURN"}],
                                  "numbers": {"pb": pb, "cl": cl, "key_mod": names["key"]}, "weapon": None, "duration": {"kind": "instant"},
                                  "source": "tianxia.talent.death.deathless_guard_corpse_command"}, "expected_damage": 0}))
        reactions.append({"block": "generic", "feature_id": "tianxia.talent.death.deathless_guard_corpse_command", "name": "Deathless Guard", "kind": "ally_damaged",
                          "costs": [], "range_ft": int(guard.get("range_ft") or 5), "requires_condition": "condition:typed.guarding",
                          "numbers": {"pb": pb, "cl": cl, "key_mod": names["key"]},
                          "effects": [{"type": "damage_modifier", "dice": {"count": guard_count, "sides": guard_sides},
                                       "formula": str(guard.get("bonus") or "pb")}]})
    for innate in [row["innate_reaction"] for row in (creature, *extra) if row.get("innate_reaction")]:
        # A creature's own always-on Reaction, not gated behind a commanded "Guard" action
        # (the Bone Guard's "Guard the Sovereign" -- "When you or an ally within 5 feet of the Bone Guard is
        # targeted by an attack, impose Disadvantage on that attack roll" -- needs no command to be active).
        reactions.append({"block": "generic", "feature_id": f"summon.{group}.innate_reaction", "name": innate["name"],
                          "kind": innate["kind"], "costs": [], "range_ft": int(innate.get("range_ft") or 5),
                          "numbers": {"pb": pb, "cl": cl, "key_mod": names["key"]}, "free": bool(innate.get("free")),
                          **({"where": innate["where"]} if innate.get("where") else {}),
                          "effects": innate["effects"]})
    for improvement in extra:
        if after := improvement.get("after_ability"):  # a form's strike rider, named special or innate reaction
            for action in actions:
                effects = action.parameters["typed"]["effects"]
                if action.source_definition_id.endswith("." + improvement["special"]):
                    effects.append(after)
                elif effects and effects[0]["type"] == "attack" and len(hit := effects[0]["on_hit"]) > 1:
                    rider = hit[-1]
                    (rider["effects"] if rider["type"] == "if_moved" else hit).append(after)
            for answer in reactions:
                if answer["feature_id"].endswith(".innate_reaction"):
                    answer["effects"] = [*answer["effects"], after]
    catalog = list(actions)
    attacks = [row for row in actions if row.target_kind == "HOSTILE_ENTITY"]
    if attacks:
        first = attacks[0]
        opportunity = ActionDefinition(source_definition_id=f"action:typed.{tag}.opportunity_attack", display_name="Opportunity Attack",
                                       owner_id=entity_id, economy=EconomyKind.REACTION, resolution_kind="TYPED",
                                       target_kind="HOSTILE_ENTITY", range_ft=first.range_ft,
                                       parameters={key: value for key, value in json.loads(first.model_dump_json())["parameters"].items()
                                                   if key != "summon_requires_command"})
        catalog.append(opportunity)
        reactions.append({"feature_id": "opportunity_attack", "name": "Opportunity Attack", "block": "opportunity", "resource_id": "",
                          "action_id": opportunity.source_definition_id, "reach_ft": int(first.range_ft or 5)})
    passives: list[dict[str, Any]] = []
    immune = [str(kind).upper() for row in (creature, *extra) for kind in row.get("immune_damage") or []]
    if immune:
        passives.append({"feature_id": f"summon.{group}.immunity", "name": f"{creature['name']} immunities", "block": "defense",
                         "kind": "immunity", "damage_types": immune, "amount": 0, "mundane_only": False, "attacks_only": False,
                         "martial_focus": False, "immune_below_cl": 0, "attack_kinds": [], "melee_only": False})
    if creature.get("immune_mundane_attacks"):
        passives.append({"feature_id": f"summon.{group}.mundane", "name": f"{creature['name']} ignores mundane attacks", "block": "defense",
                         "kind": "immunity", "damage_types": ["BLUDGEONING", "PIERCING", "SLASHING"], "amount": 0, "mundane_only": True,
                         "attacks_only": True, "martial_focus": False, "immune_below_cl": 0, "attack_kinds": [], "melee_only": False})
    resist = [str(kind).upper() for row in (creature, *extra) for kind in row.get("resist_damage") or []]
    if resist:
        passives.append({"feature_id": f"summon.{group}.resistance", "name": f"{creature['name']} resistances", "block": "defense",
                         "kind": "resistance", "damage_types": resist, "amount": 0,
                         "mundane_only": False, "attacks_only": False,
                         "martial_focus": False, "immune_below_cl": 0, "attack_kinds": [], "melee_only": False})
    vulnerable = [str(kind).upper() for kind in creature.get("vulnerable_damage") or []]
    if vulnerable:
        passives.append({"feature_id": f"summon.{group}.vulnerability", "name": f"{creature['name']} vulnerabilities", "block": "defense",
                         "kind": "vulnerability", "damage_types": vulnerable, "amount": 0, "mundane_only": False, "attacks_only": False,
                         "martial_focus": False, "immune_below_cl": 0, "attack_kinds": [], "melee_only": False})
    if creature.get("immune_conditions"):
        passives.append({"feature_id": f"summon.{group}.condition_immunity", "name": f"{creature['name']} condition immunities",
                         "block": "condition_immunity", "conditions": [str(name).lower() for name in creature["immune_conditions"]]})
    # What else its stat block says it always does ("traits"): passive rows as a fighter's abilities have them.
    passives += [{"feature_id": f"summon.{group}.{trait['name']}", "free": True, **json.loads(json.dumps(trait)),
                  "numbers": {"pb": pb, "cl": cl, "key_mod": names["key"]}} for trait in creature.get("traits") or []]
    saves = dict(mods)
    if creature.get("saves_from_owner"):
        # These printed bonuses come from the summoner, not the form's default ability scores.
        selected = ABILITIES if creature["saves_from_owner"] is True else tuple(str(a).upper() for a in creature["saves_from_owner"])
        saves.update({ability: int((owner_saves or {}).get(ability, 0)) for ability in selected if ability in ABILITIES})
    # A creature's own movement modes ride its data row (``fly_speed_ft``/``climb_speed_ft``/
    # ``swim_speed_ft``/``burrow_speed_ft``/``hover``, combat/rules/summons.json), the same fields
    # ActorTemplate carries for any fighter; absent rows keep the defaults (walk Speed only, Medium).
    # Template size is scoped to a row that names ``size_category`` explicitly (the Large Tortoise):
    # rows that only carry the older ``size`` record field (Paper Dragon, mountable beasts) keep the
    # Medium template default they had on main, so their size-gated behaviour does not change here.
    template = ActorTemplate(
        entity_id=entity_id, display_name=creature["name"], team_id="team:factory", primary_combatant=False, owner_id=owner_id,
        creature_types=printed_creature_types(creature),
        **({"size_category": str(creature["size_category"]).capitalize()} if creature.get("size_category") else {}),
        armor_class=ac, maximum_hp=hp, speed_ft=30 if creature.get("speed") == "owner" else _value(creature.get("speed") or 30, names),
        fly_speed_ft=int(creature.get("fly_speed_ft") or 0), climb_speed_ft=int(creature.get("climb_speed_ft") or 0),
        swim_speed_ft=int(creature.get("swim_speed_ft") or 0), burrow_speed_ft=int(creature.get("burrow_speed_ft") or 0),
        hover=bool(creature.get("hover")), initiative_bonus=mods["DEX"],
        strength_score=scores["STR"], dexterity_score=scores["DEX"], proficiency_bonus=pb, saving_throws=saves, resources=(),
        action_ids=tuple(row.source_definition_id for row in actions), reaction_ids=(),
    )
    reactions, passives = (mark(rows, {"all": reactions_on}) for rows in (reactions, passives))
    # An attack row may name the command that unlocks it ("requires_command"); the creature's own
    # command economy stays the source's, and owner_actions adds the owner's Command button for it.
    attack_command = next((str(row["requires_command"]) for row in attack_rows if row.get("requires_command")), None)
    return {
        "actor_id": entity_id,
        # A creature's own senses ride its bundle like a character's (combat/senses.py reads the rows);
        # its data row lists them as {"sense": ..., "range_ft": ...} entries.
        **({"senses": {"rows": [{"feature_id": source_id, "sense": str(row["sense"]), "range_ft": int(row["range_ft"]), "when": "always"}
                                 for row in creature["senses"]]}} if creature.get("senses") else {}),
        "actor_template": template.model_dump(mode="json"),
        "action_catalog": [row.model_dump(mode="json") for row in catalog],
        "typed_reactions": reactions,
        "typed_passives": passives,
        "summon": {**({"owner_ac": True} if creature["ac"] == "owner" else {}), "owner": owner_id, "group": group, "source": source_id, "arrives": source.get("arrives", "start"),
                   # Own ability-CHECK modifiers, independently of owner-derived saving throws.
                   # Integer data travels with ActorState.summon through commit/reload.
                   "ability_mods": dict(mods),
                   # One of several forms of the same ability ("Choose: Tiger, Crane ... You may maintain one Living Painting"):
                   # the forms share a family; one is out at a time and one Command reaches it.
                   **({"family": source["family"], "family_name": source.get("family_name") or source["family"]} if source.get("family") else {}),
                   # Several groups one Bonus Action commands together (Commanding Death Servants: "command any number of undead
                   # assets created by your Way of Death talents"); unlike a family, all of them may be out at once.
                   **({"command_group": source["command_group"], "command_group_name": source.get("command_group_name") or source["command_group"]}
                      if source.get("command_group") else {}),
                   **({"walks_like_owner": True} if creature.get("speed") == "owner" else {}),
                   "command": "free" if cl >= source.get("free_from_cl", 99) else source.get("command", "bonus_action"), "command_range_ft": int(source.get("command_range_ft") or 60) + sum(_value(row.get("command_range_ft") or 0, names) for row in extra),
                   **({"attack_command": attack_command} if attack_command else {}),
                   "range_ft": int(source.get("range_ft") or 30), "concentration": bool(source.get("concentration")),
                   # The printed lifetime this source gives its creature, as one word: "ends_with_summoner" means its
                   # end conditions name no length of time and only its summoner can meet them (combat/rules/summons.json
                   # 'lifetime'; read by combat/gate2_engine.py). A string, so it travels with ActorState.summon
                   # through commit/reload. Absent = the creature keeps the lifetime its own printed text already gives.
                   **({"lifetime": str(source["lifetime"])} if source.get("lifetime") else {}),
                   **({"own_will": True} if source.get("own_will") else {}),  # takes no orders: the computer plays it, whoever plays its owner
                   **({"one_hp_pool": True} if source.get("one_hp_pool") else {}),  # several bodies, one pool of Hit Points
                   **({"kin": source["kin"]} if source.get("kin") else {}),  # what other abilities call it: "beast_ally", "spirit"
                   **({"counts_as": source["counts_as"]} if source.get("counts_as") else {}),  # "counts as your Shadow Anchor"
                   # "Bonus Action commands 2 Swords", and the AC those left uncommanded give while they orbit their owner.
                   **({key: int(source[key]) for key in ("commands", "orbit_ac") if source.get(key)}),
                   **({"duration_rounds": int(source["duration_rounds"])} if source.get("duration_rounds") else {}),
                   **({"default_movement": dict(creature["default_movement"])} if creature.get("default_movement") else {}),
                   **({"size": str(creature["size"]).lower()} if creature.get("size") else {}),
                   **({"light": dict(creature["light"])} if creature.get("light") else {}),  # the table draws its glow
                   **({"bonded": True} if creature.get("bonded") else {}),
                   **({"footprint": str(creature["footprint"])} if creature.get("footprint") else {}),  # a Large non-mount (Grave Formation)
                   # A creature that only moves (a puppet: its owner strikes from its space) takes no action of its own.
                   **({"moves_only": True} if creature.get("moves_only") else {}),
                   # Several of one kind, raised one by one, and how many may be out: an ability's row counts when it is
                   # owned, and one with "while" only while that state runs.
                   **({"limit": [{key: row[key] for key in ("count", "plus", "while") if key in row} for row in source["limit"]
                                 if row.get("ability", source_id) in owned]} if source.get("limit") else {}),
                   "expected_damage": max([int(row.parameters.get("expected_damage") or 0) for row in attacks]
                                          or [_value(creature.get("worth") or 0, names)])},
    }


def compile_summons(ids: list[str], mechanics: dict[str, Any], *, owner_id: str, short: str, numbers: dict[str, Any], pb: int,
                    cl: int, plan: dict[str, Any] | None = None, mods: dict[str, int] | None = None,
                    reactions_on: str = "auto", owner_saves: dict[str, int] | None = None,
                    owner_sheet: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """(the character's creatures, {ability id: what using it does now, "_options": what the sheet offers}) -- the
    Painted Beast's own action summons the beast instead of making its Ink Fang attack itself (the typed text alone gave
    Ning Kai the beast's bite and AC); ``plan`` ({"counts": {group: n}, "beasts": [keys]}) is the owner's pick for this
    character: fewer than the most (0 leaves a group at home), and which beasts a Tamer brings.
    ``activation.summon`` adds an independent creature slot, e.g. a second decoy from a passive."""
    table = rules()
    owned = set(ids)
    names = {"pb": pb, "cl": cl, "key": int(numbers.get("key_mod") or 0), "atk": int(numbers.get("attack_bonus") or pb),
             "dc": int(numbers.get("save_dc") or 8 + pb),
             **{ability.lower(): int((mods or {}).get(ability, 0)) for ability in ABILITIES}}  # "2d8 + Constitution modifier"
    plan = dict(plan or {})
    counts = {**{key: value for key, value in plan.items() if key not in ("counts", "beasts", "mount")}, **(plan.get("counts") or {})}
    out: list[dict[str, Any]] = []
    summoning: dict[str, dict[str, Any]] = {}
    groups: list[tuple[str, str, dict[str, Any], dict[str, Any], int]] = []
    options: dict[str, Any] = {"groups": [], "tamer": False, "beast_limit": max(1, pb),
                               "beasts": [{"key": key, "name": row["name"], "cr": row.get("cr")} for key, row in table["beasts"].items() if row.get("creature_type", "Beast") == "Beast"]}
    extra_slots = {key: slot for key in ids if (slot := ((mechanics.get(key) or {}).get("activation") or {}).get("summon"))}
    bond = next((key for key, row in extra_slots.items() if row.get("bonded_animal")), None)
    for source_id, source in {**table["sources"], **extra_slots}.items():
        if source_id in ("tamer", "rider", bond) or (source.get("ability") or source_id) not in owned or not all(need in owned for need in source.get("requires") or []):
            continue
        if (mechanics.get(source_id) or {}).get("inward"):  # combat/body_variants.py: it rises within reach
            source = {**source, "range_ft": REACH}
        key = source.get("group") or source["creature"]  # a "group" reuses a creature's stats under its own name (Legion's formations)
        creature = table["beasts"][source["beast"]] if "beast" in source else source["creature"]
        if isinstance(creature, str):  # a row of the table; a Gun carries the creature's numbers itself
            creature = table["creatures"][creature]
        if source.get("name"):
            creature = {**creature, "name": source["name"]}
        most = max([_value(source.get("count", 1), names), *(row.get("count", 0) for row in source.get("limit") or [] if row.get("ability") in owned)]) \
            + sum(row.get("plus", 0) for row in [*(source.get("limit") or []), *(source.get("beyond_control") or [])] if row.get("ability") in owned)
        count = max(0, min(most, int(counts.get(key, most))))
        groups.append((key, source_id, source, creature, count))
        options["groups"].append({"group": key, "name": creature["name"], "count": count, "max": most,
                                  "arrives": source.get("arrives", "start"), **({"family": source["family"]} if source.get("family") else {}),
                                  **({"control": source["control"], "load": int(source.get("load") or 1)} if source.get("control") else {})})
        if source.get("arrives") == "action" and not source.get("per_target"):
            summoning[source_id] = {"group": key, "concentration": bool(source.get("concentration")),
                                    **({"placement_range_ft": int(source["range_ft"])}
                                       if source.get("choose_visible_space") and (count == 1 or source.get("limit")) else {})}
    from .summon_forms import families
    for family, spec, traits in families(ids, mechanics):
        if traits.get("worn"):
            continue
        for group, form in spec["forms"].items():
            source = dict(family=family, family_name=spec["name"], arrives="action", range_ft=traits.get("reach", 60),
                          command_range_ft=traits.get("reach", 60), one_hp_pool=bool(traits.get("divide")), form=True)
            creature = {**spec["base"], **form}
            if traits.get("known"):
                creature.update(ac=[[low, f"({ac})+{traits['ac']}"] for low, ac in creature["ac"]],
                                hp=[[low, f"({hp})+{traits['hp']}"] for low, hp in creature["hp"]])
            groups.append((group, spec["source"], source, creature, 2 if traits.get("divide") else 1))
    groups = _within_control_limits(groups, table, names, counts, options, owned)
    if bond:
        from .creatures import beast, sheet
        source = extra_slots[bond]
        animals = {key: body for key, body in beast.ANIMALS.items() if body["kind"] == "Beast"
                   and body["size"] in ("Tiny", "Small", "Medium") and body["cr"] in ("0", "1/8", "1/4")}
        picks = [key for key in plan.get("beasts", [source["bonded_animal"]]) if key in animals][:1]
        options.update(tamer=True, picked=picks, beast_limit=1,
                       beasts=[{"key": key, "name": body["name"], "cr": body["cr"]} for key, body in animals.items()])
        for pick in picks:
            animal = sheet({"animal": pick, "core": "base"})
            body = animals[pick]
            # Its own evolutions: an Enlarged Frame in place of the Armored Hide.
            creature = copy.deepcopy(table["creatures"][source["creature"]])
            size = body["size"]
            if cl >= 5:
                size = {"Tiny": "Small", "Small": "Medium", "Medium": "Large"}[size]
                creature.update(size=size, trained=True, mountable=True)
            creature.update(name=body["name"], scores=body["scores"], size_category=size, creature_types=["Beast"],
                            ac=[[1, "14+pb"], [20, "17+pb"]], hp=[[1, "10+(6+ccon)*cl"], [5, "20+(6+ccon)*cl"], [20, "80+(6+ccon)*cl"]])
            groups.append((f"beast1.{pick}", bond, source, creature, 1))
    elif _tamer(ids, mechanics, table.get("tamer_talents") or []):
        chosen = plan["beasts"] if "beasts" in plan else (table.get("tamer_default") or [])
        room = max(1, pb) + sum(_value(row["plus"], names) for row in table["sources"]["tamer"]["room"] if row["ability"] in owned)
        picks = [pick for pick in chosen if pick in table.get("beasts", {})][:room]
        options.update(tamer=True, picked=picks, beast_limit=room)
        for index, pick in enumerate(picks):
            groups.append((f"beast{index}.{pick}", "tamer", table["sources"]["tamer"], table["beasts"][pick], 1))
    # Mounts (combat/mounts.py): a rider with the Rider Package starts the fight in the saddle of a
    # Large beast; the sheet's ``mount`` pick ("" = none) replaces the default.
    options["mounts"] = [{"key": key, "name": row["name"]} for key, row in table["beasts"].items() if row.get("mountable") and row.get("creature_type", "Beast") == "Beast"]
    steed = next((slot["steed"] for slot in extra_slots.values() if "steed" in slot), None)
    rider = bool(steed) or owned >= set(table["sources"]["rider"]["requires"])
    if rider:
        chosen_mount = plan["mount"] if "mount" in plan else steed or table.get("mount_default", "")
        if chosen_mount in (table.get("beasts") or {}) and table["beasts"][chosen_mount].get("mountable"):
            # A built-in steed needs room before its escort. A rider’s own companions keep their usual order.
            groups.insert(0 if steed else len(groups), (f"mount.{chosen_mount}", "rider", table["sources"]["rider"], table["beasts"][chosen_mount], 1))
            options["mount"] = chosen_mount
        else:
            options["mount"] = ""
    trained = "tianxia.talent.beastmastery.lookout_mount_training" in owned  # 07_beastmastery.md, Mount Training
    riding = trained or rider
    upgrades = dict(table.get("improvements") or {})
    upgrades.update({key: upgrade for key in ids if (upgrade := ((mechanics.get(key) or {}).get("activation") or {}).get("improve_summon"))})
    for key, source_id, source, creature, count in groups:
        extra = []
        for row_id, row in upgrades.items():
            groups_for_row = row["creature"] if isinstance(row["creature"], list) else [row["creature"]]
            if row_id in owned and set(groups_for_row) & {key, source.get("family"), source.get("kin"), source.get("command_group")}:
                if row.get("score_bonus"):
                    from character_creation.feature_choices import picked
                    from .factory_compiler import _insight_record_ids
                    row = {**row, "raised_scores": picked(owner_sheet, row_id).upper().split("+") * _insight_record_ids(owner_sheet).count(row_id)}
                extra.append(row)
        for index in range(max(0, count)):
            entity_id = f"{owner_id}.summon.{key}.{index + 1}"
            level = cl
            member = creature
            for mark in (owner_sheet or {}).get("lifetime_marks", []):
                rule = mark["record"]["lifetime"]
                if rule.get("companion_bonus") and mark["choice"] == key and index == 0:
                    level = min(rule["cap"], cl + rule["companion_bonus"])
                    member = {**creature, "name": mark["given_name"]}
            bundle = _creature_bundle(owner_id=owner_id, short=short, entity_id=entity_id, group=key, creature=member,
                                      source_id=source.get("ability") or source_id, source=source, names={**names, "cl": level}, cl=level, pb=pb, extra=extra,
                                      table=table.get("companion_dice_by_cl") or {"1": "1d8"}, owned=owned, owner_saves=owner_saves or mods,
                                      reactions_on=reactions_on)
            if source_id == bond:
                from .factory_compiler import compile_character
                native = compile_character(animal, actor_id=entity_id, reaction_plan={"all": reactions_on})
                template = bundle["actor_template"]
                for field in ("speed_ft", "climb_speed_ft", "swim_speed_ft", "fly_speed_ft", "hover", "resources"):
                    if field in native["actor_template"]:
                        template[field] = native["actor_template"][field]
                if cl >= 20:
                    template.update(fly_speed_ft=90, hover=True)
                for stat in ("STR", "CON"):
                    template["saving_throws"][stat] += pb
                bundle["cl"] = cl
                bundle["senses"]["rows"].extend(native["senses"]["rows"])
                bundle["skills"] = native["skills"]
                bundle["typed_passives"].extend(native["typed_passives"])
                bundle["typed_reactions"].extend(native["typed_reactions"])
                bundle["action_catalog"][0]["parameters"]["typed"]["mundane"] = cl < 5
                for action in native["action_catalog"]:
                    if any(word in action["source_definition_id"] for word in (".natural.", ".beast.")):
                        bundle["action_catalog"].append(action)
                        template["action_ids"].append(action["source_definition_id"])
            for row in extra:
                for word in ("on_command", "uses_body"):
                    if row.get(word):
                        bundle["summon"][word] = row[word]
                if size := row.get("swarm"):
                    bundle["summon"].update(size=size, swarm=True)
            if any(row.get("anchor") for row in extra):
                bundle["summon"]["anchor"] = True
            if source_id in extra_slots:
                bundle["summon"]["independent"] = True
                if source.get("per_ally"):
                    bundle["summon"]["per_ally"] = True
            if creature.get("cover"):
                bundle["typed_passives"].append({"block":"aura", "feature_id":source_id, "name":creature["name"],
                    "radius_ft":5, "ally_cover":{"within_ft":5, "bonus":creature["cover"], "any_side":True}})
            if source.get("form"):
                bundle["summon"]["form"] = True
            if creature.get("binding"):
                bundle["summon"]["binding"] = creature["binding"]
            if count > 1:
                bundle["actor_template"]["display_name"] = f"{creature['name']} {index + 1}"
            if creature.get("mountable") and (source_id == "rider" or riding or creature.get("trained")):
                # A Large beast its owner can ride: it is drawn 2x2 (add_to_match) and can carry a rider (combat/mounts.py).
                # 5.5e Mounted Combat: only a trained animal (the Rider Package's steed, or any Tame Creature with Mount
                # Training) is a Controlled Mount; any other is an Independent Mount that acts on its own turn.
                bundle["summon"].update(mountable=True, size=str(creature.get("size") or "large"),
                                        trained=bool(source_id == "rider" or trained or creature.get("trained")), starts_mounted=bool(source_id == "rider"))
            if source.get("appearance_traits"):
                bundle["summon"]["appearance_traits"] = copy.deepcopy(source["appearance_traits"])
            out.append(copy.deepcopy(bundle))
    summoning["_options"] = options
    return out, summoning


def _within_control_limits(groups: list[tuple[str, str, dict[str, Any], dict[str, Any], int]], table: dict[str, Any],
                           names: dict[str, int], counts: dict[str, Any],
                           options: dict[str, Any], owned: set[str]) -> list[tuple[str, str, dict[str, Any], dict[str, Any], int]]:
    """Groups whose source names a shared ``control`` pool
    (summons.json "control_limits": {"death": {"limit": "pb"}}) share it -- each creature costs its source's ``load``
    (Death: "Your Death Control Limit equals your Proficiency Bonus ... Corpse Servant: 1 Control Load ... Grave Formation:
    3"; "You cannot willingly exceed your Death Control Limit"). The owner's own counts (the sheet plan) are kept first, in
    the table's order, as far as the pool allows; the other groups then fill what is left, the heaviest asset first (one Grave
    Formation before a fourth Corpse Servant). Groups without ``control`` are untouched, and a pool with a single group gives
    exactly the counts it gave before. A source's ``beyond_control`` ([{"ability", "plus"}]) are creatures of its own that load nothing."""
    limits = table.get("control_limits") or {}
    pools = {str(source["control"]) for _key, _sid, source, _creature, _count in groups if source.get("control")}
    if not pools:
        return groups
    out = list(groups)
    for pool in sorted(pools):
        left = _value((limits.get(pool) or {}).get("limit", "pb"), names)
        members = [index for index, row in enumerate(out) if row[2].get("control") == pool]
        explicit = [index for index in members if out[index][0] in counts]
        rest = sorted((index for index in members if index not in explicit), key=lambda index: (-int(out[index][2].get("load") or 1), index))
        for index in [*explicit, *rest]:
            key, source_id, source, creature, count = out[index]
            load = max(1, int(source.get("load") or 1))
            free = sum(row["plus"] for row in source.get("beyond_control") or [] if row["ability"] in owned)
            fits = min(count, max(0, left) // load + free)
            left -= min(max(0, fits - free) * load, left)
            out[index] = (key, source_id, source, creature, fits)
        for row in options["groups"]:
            match = next((entry for entry in out if entry[0] == row["group"] and entry[2].get("control") == pool), None)
            if match is not None:
                row.update(count=match[4], pool_limit=_value((limits.get(pool) or {}).get("limit", "pb"), names))
    return out


# ------------------------------------------------------------------ engine side
def register(engine: Any, bundle: dict[str, Any]) -> None:
    """Add a summoner's creatures to the engine's templates, actions and reaction rows (before the match exists)."""
    from .factory_compiler import register_bundle

    for creature in bundle.get("summons") or []:
        actor_id = register_bundle(engine.actor_templates, engine.action_catalog, creature)
        engine.typed_actor_ids.add(actor_id)
        engine.typed_reaction_rows[actor_id] = list(creature.get("typed_reactions") or [])
        engine.typed_passive_rows[actor_id] = list(creature.get("typed_passives") or [])
        engine.summon_records[actor_id] = dict(creature["summon"])
        engine.__dict__.setdefault('_summon_footprints', {})[actor_id] = _body(actor_id, creature['summon'])


def _body(actor_id: str, record: dict[str, Any]) -> Any:
    from .footprints import native_actor_footprint

    return native_actor_footprint(actor_id, record.get("size") or record.get("footprint"))


def add_to_match(engine: Any, actors: dict[str, ActorState], order: list[str], teams: dict[str, str]) -> list[str]:
    """Each summoner's creatures: after the summoner in initiative, on its side; one present from the start is placed
    on the nearest free squares to it, one called later waits off the map (inactive) at its summoner's square."""
    records = {}
    for key, record in getattr(engine, "summon_records", {}).items():
        if not record.get("per_ally"):
            records[key] = record
            continue
        # One extra body per teammate, using the same creature template. Keep the summoner's own slots separate.
        engine.typed_actor_ids.discard(key)
        owner = actors.get(record["owner"])
        for ally in actors.values():
            if owner and ally.team_id == owner.team_id and ally is not owner:
                slot = f"{key}.{ally.entity_id}"
                records[slot] = {**record, "for_ally": ally.entity_id}
                engine.typed_actor_ids.add(slot)
                engine.typed_reaction_rows[slot] = engine.typed_reaction_rows[key]
                engine.typed_passive_rows[slot] = engine.typed_passive_rows[key]
                engine.actor_templates[slot] = engine.actor_templates[key].model_copy(update={"entity_id": slot})
    for actor_id, record in records.items():
        engine.actor_footprints[actor_id] = _body(actor_id, record)
    placed: list[str] = []
    for actor_id, record in records.items():
        owner = actors.get(record["owner"])
        if owner is None:
            continue
        template = engine.actor_templates[actor_id]
        present = record["arrives"] not in ("action", "field")
        footprint = engine._footprint(actor_id)
        if footprint.width_cells > 1 or footprint.height_cells > 1:
            # A starting rider may share the steed's occupied squares; every summon otherwise uses its data footprint.
            position = _free_anchor_near(engine, owner.position, actors, footprint,
                                         around=owner.position if record.get("starts_mounted") else None) if present else owner.position
            if present and position is None and record.get("starts_mounted"):
                # A roof may have room for the rider but not its steed. Place
                # the creature nearby without inventing a saddle across floors.
                position = _free_anchor_near(engine, owner.position, actors, footprint)
        else:
            position = _free_square_near(engine, owner.position, actors) if present else owner.position
        if position is None:
            present, position = False, owner.position
        actors[actor_id] = ActorState(
            entity_id=actor_id, display_name=template.display_name, team_id=owner.team_id, primary_combatant=False,
            creature_types=template.creature_types, size_category=template.size_category,
            owner_id=owner.entity_id, armor_class=template.armor_class, maximum_hp=template.maximum_hp,
            current_hp=template.maximum_hp, position=position, speed_ft=template.speed_ft,
            fly_speed_ft=template.fly_speed_ft, climb_speed_ft=template.climb_speed_ft,
            swim_speed_ft=template.swim_speed_ft, burrow_speed_ft=template.burrow_speed_ft, hover=template.hover,
            movement_remaining_ft=template.speed_ft if present else 0, initiative_bonus=template.initiative_bonus,
            dexterity_score=template.dexterity_score, proficiency_bonus=template.proficiency_bonus,
            saving_throws=dict(template.saving_throws), skills=dict(template.skills), resources={}, resource_maximums={},
            action_ids=template.action_ids, reaction_ids=template.reaction_ids, active=present,
            action_available=False, bonus_action_available=False, reaction_available=present,
            summon={**record, "status": "present" if present else "waiting", "commanded": False},
        )
        teams[actor_id] = owner.team_id
        placed.append(actor_id)
        if present and record.get("starts_mounted") and record.get("mountable") and record.get("size") == "large":
            from . import mounts

            if owner.position.z == position.z and set(engine._actor_cells(owner)) < set(engine._actor_cells(actors[actor_id])):
                mounts.start_bond(owner, actors[actor_id])  # the rider starts in the saddle (combat/mounts.py)
    for actor_id in placed:
        owner_id = actors[actor_id].owner_id
        after = max(index for index, row in enumerate(order) if row == owner_id or actors[row].owner_id == owner_id
                    and actors[row].summon is not None)
        order.insert(after + 1, actor_id)
    return placed


def _free_anchor_near(engine: Any, anchor: Position, actors: dict[str, ActorState], footprint: Any, *,
                      around: Position | None = None, toward: Position | None = None,
                      within_ft: int | None = None, include_anchor: bool = False) -> Position | None:
    """The nearest anchor whose whole footprint is on the map, unblocked and free of other creatures; with ``around``, only
    an anchor whose footprint holds that square (the rider's own, which does not count as taken).
    Placement uses full creature volumes and supported elevations (the owner's
    floor or the ground). A starting saddle must be on the rider's elevation;
    creatures above/below another floor do not occupy its space. The same seam
    serves starting companions and automatic action summons, of every size.
    Active life state alone does not occupy space: the general battlefield-presence
    query also governs automatic summon placement, including restored creatures."""
    from itertools import product
    from .space import volume

    taken = {cell for other in actors.values() if other.active and engine._on_battlefield(other)
             and (around is None or other.position != around)
             for cell in volume(other.position, engine._footprint(other))}
    best = None
    elevations = (anchor.z,) if around is not None else tuple(dict.fromkeys((anchor.z, 0)))
    for z, y in product(elevations, range(engine.grid.height)):
        for x in range(engine.grid.width):
            candidate = Position(x=x, y=y, z=z)
            cells = footprint.occupied_cells(candidate) if footprint is not None else ((x, y),)
            if around is not None and (around.x, around.y) not in cells:
                continue
            if not engine.grid.volume_legal(candidate, footprint=footprint, occupied_cells=taken):
                continue
            if engine.grid.drop_at(candidate, footprint) if not z else not (engine.grid.roof_supported(candidate, footprint) or any(
                    engine.grid.terrain_at((cx, cy, z - 1), "BLOCKED") for cx, cy in cells)):
                continue
            distance = engine.grid.distance_ft(anchor, candidate)
            if (distance == 0 and around is None and within_ft != 0 and not include_anchor) or (within_ft is not None and distance > within_ft):
                continue
            key = (distance, engine.grid.distance_ft(candidate, toward) if toward is not None else 0, y, x, z)
            if best is None or key < best[0]:
                best = (key, candidate)
    return best[1] if best else None


def _free_square_near(engine: Any, anchor: Position, actors: dict[str, ActorState]) -> Position | None:
    """One-cell placement uses the same physical-presence contract as whole footprints."""
    return _free_anchor_near(engine, anchor, actors, None)


def never_entered_play(actor: Any) -> bool:
    """Whether ``actor`` is a summon made at fight start for a later call that has not appeared yet.

    The engine's own marker: add_to_match records such a creature with status "waiting" (inactive, standing on its
    owner's square), and only summon() or a SUMMON_APPEARED event makes it "present"; nothing sets "waiting" again.
    Defeated ("destroyed"), dismissed and hidden creatures are never waiting, and a primary fighter has no summon
    record. General seam for presentation shortcuts (combat/presentation.py project, combat/gate5_service.py
    presentation, combat/tabletop_service.py state): such a creature is off the map and takes part in nothing, so
    its action rows, feature rows and menu work are skipped until the read after it is summoned. Accepts an engine
    actor or a saved/projected actor dict.
    """
    summon = actor.get("summon") if isinstance(actor, dict) else getattr(actor, "summon", None)
    return isinstance(summon, dict) and summon.get("status") == "waiting"


def unled(engine: Any, owner: ActorState, creature: ActorState) -> bool:
    """Whether the creature its summoner brought no longer answers to them: it fights for another side, or for nobody (rule "no_master")."""
    from .typed_executor import condition_rules

    return creature.team_id != owner.team_id or any(rule.get("no_master") for rule in condition_rules(creature))


def of_group(engine: Any, owner: ActorState, creature: ActorState, group: str) -> bool:
    """Whether the creature is one of the owner's of this group, family, command group or ``kin`` (combat/rules/summons.json:
    "beast_ally", "spirit"). "assigned:<group>" is the per-ally body assigned to this ally.
    "mount" is whichever creature the owner rides, "pack" the owner and its Beast Allies, "servant" any creature it has brought,
    "kind:undead" its creatures of that kind."""
    if group == "mount":
        from .mounts import mount_of

        return mount_of(engine, owner) is creature
    if group == "beast_ally":  # and any creature an ability has tamed for now
        from .relations import bars

        if any(bar.get("joins_side") and held.source_actor_id == owner.entity_id for _, held, bar in bars(creature)):
            return True
    if creature.summon and creature.summon.get("owner") == owner.entity_id and unled(engine, owner, creature):
        return False
    if group == "pack":
        return creature is owner or of_group(engine, owner, creature, "beast_ally")
    record = creature.summon or {}
    if group == "servant":
        return record.get("owner") == owner.entity_id
    if group.startswith("kind:"):
        from .creature_types import matches
        return record.get("owner") == owner.entity_id and matches(creature, [group[5:]])
    if group.startswith("assigned:"):
        return record.get("for_ally") == owner.entity_id and record["group"] == group[9:]
    return record.get("owner") == owner.entity_id and group in (
        record["group"], record.get("family"), record.get("command_group"), record.get("kin"))


def owned_by(engine: Any, owner_id: str, group: str | None = None) -> list[ActorState]:
    """The summoner's creatures; ``group`` is a word ``of_group`` knows."""
    owner = engine.state.actors[owner_id]
    return [actor for actor in engine.state.actors.values()
            if (of_group(engine, owner, actor, group) if group else actor.summon is not None and actor.summon["owner"] == owner_id)]


def counted_as(engine: Any, owner: ActorState, area: str) -> list[ActorState]:
    """The summoner's standing creatures that are, or count as, ground of this name (a Raised Pane is a Glass Surface); "a or b": either."""
    return [creature for creature in owned_by(engine, owner.entity_id)
            if creature.active and {creature.summon.get("counts_as"), creature.display_name.lower()} & set(area.split(" or "))]


def nearest(engine: Any, owner: ActorState, group: str, who: ActorState, within_ft: int | None = None) -> ActorState | None:
    """The summoner's creature of the group closest to ``who``, within that distance (without one: anywhere its commands reach)."""
    feet = {creature.entity_id: engine._distance_actor_to_actor(who, creature) for creature in owned_by(engine, owner.entity_id, group)
            if creature.active and creature is not who}
    return engine.state.actors[min(feet, key=feet.get)] if feet and min(feet.values()) <= (
        within_ft if within_ft is not None else (engine.state.actors[min(feet, key=feet.get)].summon or {}).get("command_range_ft", 120)) else None


def in_command(engine: Any, owner: ActorState, group: str) -> list[ActorState]:
    """Present, within this creature's own command range, whether or not commanded this round."""
    from .typed_executor import absent

    return [actor for actor in owned_by(engine, owner.entity_id, group)
            if actor.active and actor.summon["status"] == "present" and not absent(actor)
            and engine._distance_actor_to_actor(owner, actor) <= actor.summon["command_range_ft"]]


def commandable(engine: Any, owner: ActorState, group: str) -> list[ActorState]:
    """The group's creatures a command now reaches: on the map, not yet commanded this round, within range.

    A creature away from the battlefield, or whose owner is,
    is out of the command. Otherwise the group's own reach decides.
    """
    from .typed_executor import command_reachable, condition_rules

    if any(rule.get("no_commands") for rule in condition_rules(owner, engine=engine)):
        return []
    reach = [actor for actor in in_command(engine, owner, group) if not actor.summon["commanded"]]
    return [actor for actor in reach if command_reachable(engine, owner, group, actor) is not False]


def on_turn_start(engine: Any, actor: ActorState) -> bool:
    """Called as any turn begins; True when this creature's turn passes by itself (not on the map, or uncommanded:
    it takes the Dodge action).  A summoner's turn is when its creatures' commands of the round before lapse."""
    # Timed departures belong exclusively to gate2_engine's expire_summons,
    # before any turn-start gameplay.
    from .summon_forms import begin_turn
    for creature in owned_by(engine, actor.entity_id):
        creature.summon["commanded"] = False
    begin_turn(engine, actor)
    record = actor.summon
    if record is None:
        return False
    if not actor.active or record["status"] != "present":
        return True
    actor.bonus_action_available = False  # a commanded creature takes one action from its stat block, no bonus action
    if record.get("mountable"):
        from . import mounts  # a Controlled Mount acts on its rider's turn, so its own passes (5.5e Mounted Combat)

        if mounts.turn_passes(engine, actor):
            return True
        if record["command"] == "mount":  # ridden independently, or riderless: it acts as it likes
            return False
    if record.get("moves_only"):
        actor.action_available = False
        return not record["commanded"]
    owner = engine.state.actors[record["owner"]]
    if record.get("bonded") and incapacitated(owner):  # its Incapacitated Directive: it defends them by itself
        record["commanded"] = True
    if record.get("unbound") or actor.team_id != owner.team_id or (record["command"] == "free" or record["commanded"]) and not unled(engine, owner, actor):
        return False
    default_companion_movement(engine, actor)
    actor.action_available = False
    actor.movement_remaining_ft = 0
    engine._remove_condition(actor, "condition:core.dodge", COMMAND_SOURCE)
    engine._apply_condition(actor, "condition:core.dodge", COMMAND_SOURCE, actor.entity_id, expires_on="START_OF_SELF_NEXT_TURN")
    engine._append_event("COMPANION_DEFAULT_APPLIED", COMMAND_SOURCE, actor_id=actor.entity_id, payload={"behavior": "DODGE"})
    return True


def one_pool(engine: Any, creature: ActorState) -> list[ActorState]:
    """The other bodies that share this creature's Hit Points ("one_hp_pool" in summons.json)."""
    record = creature.summon or {}
    return [other for other in owned_by(engine, record["owner"], record["group"]) if other is not creature and other.active] if record.get("one_hp_pool") else []


def struck_already(engine: Any, creature: ActorState, source_id: str, intent: Any) -> bool:
    """Whether this area has harmed another body of the same pool in this use: it harms the pool once."""
    from .typed_reactions import _typed

    if intent is None or not one_pool(engine, creature) or not (_typed(engine, source_id).get("area") or {}).get("size_ft"):
        return False
    use = (intent.intent_id, source_id, creature.summon["owner"], creature.summon["group"])
    before, engine._pool_struck = getattr(engine, "_pool_struck", None), use
    return before == use


def share_hp(engine: Any, creature: ActorState, source_id: str) -> None:
    """The bodies of one pool stand at the Hit Points this one was left with, and fall together."""
    for other in one_pool(engine, creature):
        before, other.current_hp = other.current_hp, creature.current_hp
        engine._append_event("HIT_POINTS_SET", source_id, actor_id=creature.summon["owner"], target_ids=(other.entity_id,),
                             payload={"before": before, "after": other.current_hp})
        if not other.current_hp:
            engine._defeat(other, source_id)


def on_defeat(engine: Any, target: ActorState) -> None:
    if target.summon is not None and target.summon["status"] == "present":
        target.summon["status"] = "destroyed"
        if target.summon.get("form"):
            from .summon_forms import departed
            departed(engine, target, destroyed=True)


def on_concentration_end(engine: Any, owner: ActorState, source_id: str, reason: str) -> None:
    """A Concentration summon (the Painted Beast) leaves when its summoner's Concentration on it ends.  One of several
    forms of an ability (a Living Painting's Tiger) leaves only when the Concentration on its own form's action ends:
    that action names its group, so calling the Crane while the Tiger is out takes the Tiger away and not the Crane."""
    form = getattr(engine, "action_catalog", {}).get(source_id)
    group = (getattr(form, "parameters", None) or {}).get("summon_group") if form is not None else None
    for creature in owned_by(engine, owner.entity_id):
        record = creature.summon
        named = record["group"] == group if group else ("." + source_id.split("#", 1)[0]).endswith("." + record["source"])
        if (record["concentration"] and named or record.get("held_by") and source_id.split("#", 1)[0].endswith("." + record["held_by"])) \
                and record["status"] == "present" and creature.active:
            _leave(engine, creature, "dismissed", reason)


def dismiss(engine: Any, creature: ActorState, reason: str, *, log: str | None = None) -> None:
    """Recorded departure shared by lifetime hooks and other summon lifecycle callers."""
    _leave(engine, creature, 'dismissed', reason, log=log)


def _leave(engine: Any, creature: ActorState, status: str, reason: str, *, log: str | None = None) -> None:
    if not creature.summon or creature.summon.get("status") != "present":
        return
    creature.active = False
    creature.action_available = creature.bonus_action_available = creature.reaction_available = False
    creature.movement_remaining_ft = 0
    creature.summon["status"] = status
    if creature.summon.get("form"):
        from .summon_forms import departed
        departed(engine, creature)
    engine._append_event("SUMMON_DISMISSED", creature.summon["source"], actor_id=creature.entity_id,
                         payload={"owner": creature.summon["owner"], "reason": reason, **({"log": log} if log else {})})
    if status == "dismissed":
        from .field_pickups import went_home
        went_home(engine, creature)


def called(engine: Any, owner: ActorState, group: str) -> list[ActorState]:
    """The group's creatures the next call brings: all of them, or one more where a "limit" says how many may be out
    (past the limit the first one out is raised anew)."""
    creatures = [body for body in owned_by(engine, owner.entity_id, group)  # one that only counts as its kin has a call of its own
                 if body.summon["group"] == group or not body.summon.get("independent") and body.summon.get("kin") != group]
    if not creatures or not creatures[0].summon.get("limit"):
        return creatures
    from .typed_executor import active

    out = [creature for creature in creatures if creature.active]
    waiting = [creature for creature in creatures if not creature.active]
    rows = [row for row in creatures[0].summon["limit"] if not row.get("while") or active(engine, owner, row["while"])]
    limit = max(row.get("count", 0) for row in rows) + sum(row.get("plus", 0) for row in rows)
    return waiting[:1] if len(out) < limit else out[:1]


def summon(engine: Any, owner: ActorState, group: str, source_id: str, near: Position | None = None,
           *, destination: Position | None = None, action: Any = None, beside: tuple[Position, int | None] | None = None,
           duration: dict[str, Any] | None = None, held_by: str | None = None,
           for_ally: str | None = None, restore: bool = False, slot: ActorState | None = None) -> list[str]:
    """Bring the group's creatures onto the map beside the summoner (toward ``near``, e.g. the nearest foe), or within
    ``beside`` = (that place, feet), fresh. ``held_by``: the ability whose Concentration keeps it here ("it disappears when Paper Heaven ends").
    Calling one that is already out calls it again ("only one Painted Beast may be active at a time")."""
    arrived: list[str] = []
    from .history_feed import note
    from .typed_executor import condition_rules

    if any(rule.get("no_summoning") for rule in condition_rules(owner)):
        note(engine, source_id, owner, f"{owner.display_name} cannot summon anything now.")
        return arrived
    for creature in [slot] if slot is not None else called(engine, owner, group):
        if creature.summon.get("for_ally") != for_ally or restore and creature.summon["status"] != "destroyed":
            continue
        if destination is not None and not arrived:
            from .cell_placement import legal
            if action is None or not legal(engine, owner, action, destination):
                engine._append_event('SUMMON_BLOCKED', source_id, actor_id=owner.entity_id,
                    target_ids=(creature.entity_id,), payload={'reason': 'the chosen space is unavailable'})
                continue
        record = creature.summon
        for other in owned_by(engine, owner.entity_id, record.get("family")) if record.get("family") else []:
            if other is not creature and other.active and other.summon["group"] != record["group"] and other.summon["status"] == "present":
                _leave(engine, other, "dismissed", "REPLACED")  # "You may maintain one Living Painting": the new form takes its place
        was_active = creature.active
        if creature.active:
            creature.active = False  # re-placed below, anywhere in range
        spot = destination if destination is not None and not arrived else _free_anchor_near(  # the others of a group stand beside the first
            engine, beside[0] if beside else destination or owner.position, engine.state.actors, engine._footprint(creature),
            toward=near, include_anchor=beside is not None and beside[1] is None, within_ft=beside[1] if beside else int(record["range_ft"]))
        if spot is None:
            creature.active = was_active
            engine._append_event("SUMMON_BLOCKED", source_id, actor_id=owner.entity_id, target_ids=(creature.entity_id,),
                                 payload={"reason": "no free space in range"})
            continue
        from .zones import appearance
        from .typed_executor import summon_check

        if summon_check(engine, owner, creature, spot, was_active, source_id) is False:  # its summoner or it is away from the battlefield
            creature.active = was_active
            engine._append_event("SUMMON_BLOCKED", source_id, actor_id=owner.entity_id, target_ids=(creature.entity_id,),
                                 payload={"reason": "an effect prevents the summoning"})
            continue
        creature.position = spot
        creature.current_hp, creature.temporary_hp = creature.maximum_hp, 0
        # A fresh body ends the old body's effects through the same lifecycle
        # as dismissal/expiry. Never silently discard subscriber-owned links.
        from . import concentration
        concentration.end_all_copies(engine, creature, "REPLACED")
        for iid, condition in list(creature.conditions.items()):
            engine._remove_condition_instance(creature, iid, source_id, expected=condition)
        for mid, modifier in list(creature.modifiers.items()):
            engine._remove_modifier_instance(creature, mid, source_id, expected=modifier)
        creature.active = True
        creature.reaction_available = True
        creature.action_available = creature.bonus_action_available = False  # it acts on its own turn, after this one
        creature.movement_remaining_ft = 0
        if record.get("uses_body"):
            from .area_safety import is_corpse, held_down

            record.pop("body", None)
            for body in engine.state.actors.values():
                if body.position == creature.position and is_corpse(body) and not held_down(engine, body):
                    body.turn_flags["_round_body_spent"] = True
                    record["body"] = body.entity_id
                    break
        record.update(status="present", commanded=bool(record.get("form")))
        record.pop("held_by", None)
        if held_by:
            record["held_by"] = held_by
        if record.get("walks_like_owner"):
            creature.speed_ft = owner.speed_ft
        # The approved h64 rider's lifetime data. Boundary consumption lives in
        # one plug-in; no late on_turn_start sweep remains here.
        form = engine.action_catalog.get(source_id)
        if form is None:
            form = engine.action_catalog.get(source_id.split('#', 1)[0])
        typed = (getattr(form, 'parameters', None) or {}).get('typed') or {}
        duration = duration or typed.get('duration') or {}
        from .typed_executor import duration_expiry, duration_turn
        if duration_turn(duration.get('kind') or ''):
            record['expires_on'] = duration_expiry(engine, duration, source=owner, holder=creature)
            record['duration_text'] = duration['kind'].replace('_', ' ')
        elif str(duration.get('kind') or '').lower() in {'rounds', 'minutes'}:
            amount = int(duration.get('amount') or 1)
            kind = str(duration['kind']).lower()
            record['expires_on'] = duration_expiry(engine, duration)
            record['duration_text'] = f"{amount} {kind[:-1] if amount == 1 else kind}"
        engine._append_event("SUMMON_APPEARED", source_id, actor_id=owner.entity_id, target_ids=(creature.entity_id,),
                             payload={"position": spot.model_dump(mode="json"), "group": group})
        from .typed_reactions import on_event
        on_event(engine, {"kind": "summon_arrived", "actor": owner, "subject": creature, "source_id": source_id})
        if creature.active:
            appearance(engine, owner, creature, source_id)
            arrived.append(creature.entity_id)
    return arrived


def orbit_ac(engine: Any, owner: ActorState) -> int:
    """The bonus of creatures that orbit their owner ("uncommanded swords grant +1 AC"), once however many do."""
    return max((creature.summon["orbit_ac"] for creature in engine.state.actors.values()
                if creature.summon and creature.summon.get("orbit_ac") and creature.active and not creature.summon["commanded"]
                and creature.summon["owner"] == owner.entity_id), default=0)


def command(engine: Any, owner: ActorState, group: str, source_id: str) -> list[str]:
    commanded = [creature.entity_id for creature in commandable(engine, owner, group)]
    if commanded and engine.state.actors[commanded[0]].summon.get("commands"):
        commanded = commanded[:engine.state.actors[commanded[0]].summon["commands"]]
    for creature_id in commanded:
        engine.state.actors[creature_id].summon["commanded"] = True
    engine._append_event("SUMMONS_COMMANDED", source_id, actor_id=owner.entity_id, target_ids=tuple(commanded), payload={"group": group})
    return commanded


def owner_actions(bundle_summons: list[dict[str, Any]], *, owner_id: str, short: str, numbers: dict[str, Any]) -> list[ActionDefinition]:
    """One "Command" Bonus Action per commanded group (tamed beasts need none); the forms of one ability share one, and so do
    the groups of one ``command_group`` (every Death servant: one command reaches all of them). A creature whose own
    command is free but whose improvement attack names a Bonus Action command (``attack_command``) gets the button too."""
    out = []
    seen: set[str] = set()

    def key_of(record: dict[str, Any]) -> str:
        return record.get("command_group") or record.get("family") or record["group"]

    for creature in bundle_summons:
        record = creature["summon"]
        key = key_of(record)
        if (record["command"] != "bonus_action" and record.get("attack_command") != "bonus_action") or key in seen:
            continue
        seen.add(key)
        name = record.get("command_group_name") or record.get("family_name") or creature["actor_template"]["display_name"].rstrip(" 0123456789")
        members = [other for other in bundle_summons if key_of(other["summon"]) == key]
        out.append(ActionDefinition(
            source_definition_id=f"action:typed.{short}.command.{key}", display_name=f"Command {name}", owner_id=owner_id,
            economy=EconomyKind.BONUS_ACTION, resolution_kind="TYPED", target_kind="SELF", range_ft=None,
            # own_card_text: the command names its own text (combat/action_text.py); "source" is the summoning talent,
            # kept for engine tracing, and must not be printed as this button's card.
            parameters={"typed": {"effects": [{"type": "command_summons", "group": key}, *record.get("on_command", ())], "numbers": numbers, "weapon": None,
                                  "duration": {"kind": "instant"}, "source": record["source"], "own_card_text": True},
                        # The whole group acts on one command (five Corpse Servants valued as one
                        # lost every turn to a single Bonded Spirit and stood Dodging all fight).
                        "summon_command": key,
                        "expected_damage": sum(int(other["summon"].get("expected_damage") or 0) for other in members)
                        if record.get("command_group") else
                        max(sum(int(other["summon"].get("expected_damage") or 0) for other in members
                                if other["summon"]["group"] == group)
                            for group in {other["summon"]["group"] for other in members})}))
    return out




from typing import Any


DURATION_SOURCE = "system:combat.summon_duration"
DURATION_CONDITION = "condition:core.summon_duration"


def describe_summon_duration(engine: Any, holder: Any, row: dict[str, Any], data: dict[str, Any]) -> dict[str, str] | None:
    """Explain the internal duration marker in plain language on the table."""
    if row.get("source_definition_id") != DURATION_SOURCE:
        return None
    record = getattr(holder, "summon", None) or {}
    owner = engine.state.actors.get(record.get("owner") or "")
    owner_name = getattr(owner, "display_name", None) or "its summoner"
    group = str(record.get("group") or "")
    source = {"bone_guard": "Bone Guard Manifestation", "talisman_spirit": "Talisman Spirit"}.get(
        group.casefold(), group.replace("_", " ").title() or "Summoning")
    return {"source_ability": source,
            "rules": f"{source} summons this companion for 1 minute. It vanishes at the start of {owner_name}'s turn when that time ends."}


def record_summon_duration(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Attach configured rounds to an appeared summon through replayable condition events."""
    if event_type != "SUMMON_APPEARED":
        return
    for actor_id in kwargs.get("target_ids") or ():
        creature = engine.state.actors.get(actor_id)
        record = getattr(creature, "summon", None) or {}
        rounds = int(record.get("duration_rounds") or 0)
        if creature is None or rounds <= 0:
            continue
        from . import effect_endings

        engine._apply_condition(creature, DURATION_CONDITION, DURATION_SOURCE, record["owner"],
                                expires_on=effect_endings.round_token(engine, rounds))


def dismiss_expired_summon(engine: Any, holder: Any, row: Any) -> None:
    """A due duration removes its summoned body; dismissal is recorded in the event journal."""
    if getattr(row, "source_definition_id", None) != DURATION_SOURCE:
        return
    record = getattr(holder, "summon", None) or {}
    if record.get('expires_on'):
        return  # The persisted summon clock owns dismissal; this condition is its display marker.
    if record.get("status") == "present":

        _leave(engine, holder, "dismissed", "DURATION_ENDED")


def default_companion_movement(engine: Any, actor: Any) -> None:
    """Follow a linked owner before Dodge when an uncommanded summon has a follow policy."""
    record = getattr(actor, "summon", None) or {}
    policy = record.get("default_movement") or {}
    owner = engine.state.actors.get(record.get("owner") or "")
    if (not policy or policy.get("kind") != "follow_owner" or owner is None or not owner.active or not actor.active
            or record.get("status") != "present" or record.get("commanded") or record.get("command") == "free"
            or record.get("mountable")):
        return

    move_toward_owner(engine, actor, owner, int(policy.get("within_ft") or 0))


# ---- Movement helper shared by data-driven companion policies ----
from .gate2_runtime_models import ActionIntent


def move_toward_owner(engine: Any, creature: Any, owner: Any, within_ft: int) -> None:
    """Move as far toward the owner as possible within this turn's legal movement budget."""
    if within_ft < 0 or engine._distance_actor_to_actor(owner, creature) <= within_ft:
        return
    current_distance = engine._distance_actor_to_actor(creature, owner)
    candidates = engine._movement_candidates(creature)
    choices = []
    for candidate in candidates:
        destination = candidate.destination
        if destination is None or destination == creature.position:
            continue
        distance = engine._distance_actor_to_actor(creature, owner, actor_position=destination)
        if distance >= current_distance:
            continue
        choices.append(((distance > within_ft, distance, candidate.movement_cost_ft, destination.y, destination.x), candidate))
    if not choices:
        return
    candidate = min(choices, key=lambda row: row[0])[1]
    outer_intent = getattr(engine, "_active_intent", None)
    intent = ActionIntent(intent_id=f"companion-move:{engine.state.event_sequence}:{creature.entity_id}",
                          decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                          state_version=candidate.state_version, actor_id=creature.entity_id,
                          target_ids=candidate.target_ids, destination=candidate.destination,
                          # The follow move is part of the owner's end-turn
                          # transaction. Preserve its answered reaction choices
                          # so commit/replay resolve exactly like the preview.
                          reaction_decisions=getattr(outer_intent, "reaction_decisions", ()))
    previous = (getattr(engine, "_active_intent", None), getattr(engine, "_active_candidate", None),
                getattr(engine, "_active_action_source_id", None))
    engine._active_intent, engine._active_candidate = intent, candidate
    engine._active_action_source_id = candidate.source_definition_id
    try:
        engine._resolve_movement(creature, candidate, intent)
    finally:
        engine._active_intent, engine._active_candidate, engine._active_action_source_id = previous


# ---- Expire summons at the native turn boundary using their persisted lifetime data ----
