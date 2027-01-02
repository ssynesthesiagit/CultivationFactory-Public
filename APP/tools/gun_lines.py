"""One line per Gun: authority/typed_mechanics/gun/<page>.jsonl becomes its typed record and its printed entry in Book 8.

The line says what the Gun does; its numbers come from gun/table.json by rank and role. A page file opens with its
family: {"family": ..., "line": ...}. gun/moves.json holds the written moves, lines of the same words that need several Gun;
gun/recipes.json which Gun become another one.
The words of a line are listed in gun/LINES.md.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
LINES = APP / "authority/typed_mechanics/gun"
BOOK = "08_book_of_jars"
SINGLE = "\n## Single Gun\n"
TABLE = json.loads((LINES / "table.json").read_bytes())
ID = "tianxia.gun."
ABILITIES = {"str": "Strength", "dex": "Dexterity", "con": "Constitution", "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma"}
TYPES = {"acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic", "piercing", "poison", "psychic", "radiant", "slashing", "thunder"}
CONDITIONS = {"restrained", "frightened", "blinded", "poisoned", "stunned", "silenced", "charmed", "deafened", "paralyzed",
              "grappled", "incapacitated", "unconscious", "invisible"}
LASTS = {"round": ("until_start_of_your_next_turn", "until the start of your next turn"),
         "turn": ("until_end_of_its_next_turn", "until the end of {its} next turn"),
         "yours": ("until_end_of_your_next_turn", "until the end of your next turn"),
         "minute": ("one_minute", "for 1 minute"), "hour": ("one_hour", "for 1 hour"),
         "scene": ("until_end_of_scene", "until the end of the scene")}
FACTS = {"hp": "current and maximum Hit Points", "ac": "Armor Class", "saves": "best and worst saves", "speeds": "Speeds",
         "conditions": "conditions", "defenses": "resistances and immunities", "cl": "Cultivation Level", "current_cp": "remaining energy"}
ON = {"hit": ({"event": "own_hit", "by": "self", "limit": "once_per_turn"}, "once per turn, when you hit with an attack"),
      "melee_hit": ({"event": "own_hit", "by": "self", "melee": True, "limit": "once_per_turn"}, "once per turn, when you hit with a melee attack"),
      "start": ({"event": "own_turn_start", "by": "self"}, "at the start of your turn"),
      "bloodied_start": ({"event": "own_turn_start", "by": "self", "self": "bloodied"}, "at the start of your turn while you are Bloodied"),
      "struck": ({"event": "hit", "by": "enemy", "on": "self", "melee": True, "limit": "once_per_round"}, "once per round, when a melee attack hits you"),
      "hurt": ({"event": "damaged", "by": "enemy", "on": "self", "limit": "once_per_round"}, "once per round, when an enemy damages you"),
      "missed": ({"event": "missed", "by": "enemy", "on": "self", "limit": "once_per_round"}, "once per round, when an attack misses you"),
      "kill": ({"event": "own_kill", "by": "self"}, "when you drop an enemy to 0 Hit Points"),
      "initiative": ({"event": "initiative", "by": "self"}, "when you roll initiative")}
WHEN = {"hit": ({"kinds": ["hit"]}, "An enemy hits you with an attack", "When an enemy hits you with an attack"),
        "melee_hit": ({"kinds": ["hit"], "melee_only": True}, "A melee attack hits you", "When a melee attack hits you"),
        "ranged_hit": ({"kinds": ["hit"], "ranged_only": True}, "When a ranged attack hits you", "When a ranged attack hits you"),
        "missed": ({"kinds": ["missed"]}, "An enemy misses you with an attack", "When an enemy misses you with an attack"),
        "damaged": ({"kinds": ["damaged"]}, "You take damage", "When you take damage"),
        "ally_damaged": ({"kinds": ["ally_damaged"]}, "An ally takes damage", "When an ally takes damage"),
        "falls": ({"kinds": ["any_drop_to_zero"], "any_subject": True}, "When another creature drops to 0 Hit Points",
                  "When another creature drops to 0 Hit Points"),
        "targeted": ({"kind": "attacked"}, "An enemy attacks you", "When an enemy attacks you, before the roll counts"),
        "dying": ({"kind": "drop_to_zero"}, "You would drop to 0 Hit Points", "When you would drop to 0 Hit Points"),
        "save_failed": ({"kind": "creature_save_failed", "includes_self": True, "where": {"subject": "self"}}, "You fail a save", "When you fail a save")}


def at(row, rank):
    return row[rank - 1] if isinstance(row, list) else row


def join(words, last=" and "):
    return last.join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def dice(size, rank):
    count, sides = at(TABLE["sizes"][size], rank).split("d")
    return {"count": int(count), "sides": int(sides)}


def voiced(words, you):
    """"take{s}": what you take, and what it takes."""
    for mark, (first, third) in {"{s}": ("", "s"), "{is}": ("are", "is"), "{has}": ("have", "has"), "{its}": ("your", "its"), "{it}": ("you", "it")}.items():
        words = words.replace(mark, first if you else third)
    return words


class Item:
    """One short order ("deal heavy fire", "me heal small", "frightened for minute") as typed effects and as words."""

    def __init__(self, text, rank, subject, name, save=None, area=0):
        self.me = text.startswith("me ")
        words = text.removeprefix("me ").split()
        self.rank, self.save, self.area = rank, save, area
        self.to = "self" if self.me or subject == "self" else subject
        self.last = words[words.index("for") + 1] if "for" in words else None
        words = words[:words.index("for")] if "for" in words else words
        verb, self.args = words[0], words[1:]
        if verb in CONDITIONS:
            verb, self.args = "condition", [verb]
        self.effects, self.says, self.until = [], "", ""
        getattr(self, "do_" + verb)()
        for effect in self.effects:
            effect.setdefault("applies_to", self.to)
            if effect["type"] in ("state", "rider_damage_state"):  # two of them on one Gun stand side by side
                effect.update(name=f"{name} {verb}", label=f"{name}: {voiced(self.says, False)}")

    def size(self, default):
        size = next((a for a in self.args if a in TABLE["sizes"]), default)
        roll = {"dice": dice(size, self.rank)}
        said = at(TABLE["sizes"][size], self.rank)
        if size in ("strike", "heal"):
            roll["formula"] = "key_ability_modifier"
            said += " + your key ability modifier"
        return roll, said

    def feet(self, row):
        return next((int(a) for a in self.args if a.isdigit()), at(TABLE["feet"][row], self.rank))

    def number(self, row):
        return next((int(a) for a in self.args if a.isdigit()), at(TABLE[row], self.rank))

    def types(self):
        return [a for word in self.args for a in word.split(",") if a in TYPES]

    def lasting(self, default):
        last = self.last or default
        if last == "save":
            self.until = "for 1 minute (it repeats the save at the end of each of its turns)"
            return {"duration": "one_minute", "repeat_save": {"ability": self.save.upper(), "when": "end"}}
        self.until = LASTS[last][1]
        return {"duration": LASTS[last][0]}

    def state(self, default, rule, **data):
        self.effects = [{"type": "state", **self.lasting(default), "rule": rule, **data}]

    def rider(self, default, **data):
        self.effects = [{"type": "rider_damage_state", **self.lasting(default), **data}]

    def damage(self, size):
        roll, said = self.size(size)
        kinds = self.types()
        return {"type": "damage", "applies_to": "target", "damage_types": kinds, **roll}, f"{said} {kinds[0].capitalize()}"

    # harm
    def do_deal(self):
        effect, said = self.damage("heavy")
        self.effects = [{**effect, "applies_to": self.to}]
        self.says = f"take{{s}} {said} damage"

    def do_bleed(self):
        effect, said = self.damage("tick")
        self.rider("minute", own_turn_start=[effect])
        self.says = f"take{{s}} {said} damage at the start of each of {{its}} turns"

    def do_condition(self):
        condition = self.args[0]
        self.effects = [{"type": "condition", "condition": condition, **self.lasting("minute" if condition == "invisible" else "turn")}]
        self.says = "{is} " + condition.capitalize()

    def do_prone(self):
        self.effects = [{"type": "condition", "condition": "prone", "duration": None}]
        self.says = "fall{s} Prone"

    def do_push(self, way="away", said="pushed"):
        feet = self.feet("shove")
        self.effects = [{"type": "forced_movement", "direction": way, "distance_ft": feet}]
        self.says = f"{{is}} {said} {feet} feet " + ("away from" if way == "away" else "toward") + " you"

    def do_pull(self):
        self.do_push("toward", "pulled")

    def do_disarm(self):
        self.effects = [{"type": "drop_item"}]
        self.says = "drop{s} one thing {it} hold{s}"

    def do_slow(self):
        feet = self.feet("drag")
        self.effects = [{"type": "speed", "amount": -feet, **self.lasting("round")}]
        self.says = f"lose{{s}} {feet} feet of Speed"

    def do_stop(self):
        self.effects = [{"type": "speed", "becomes": 0, **self.lasting("round")}]
        self.says = "{has} a Speed of 0"

    def do_noreact(self):
        self.effects = [{"type": "reaction_denied", **self.lasting("round")}]
        self.says = "cannot take Reactions"

    def do_noheal(self):
        self.state("round", {"healing_denied": True})
        self.says = "cannot regain Hit Points"

    def do_banish(self):
        last = self.lasting("turn")
        self.effects = [{"type": "spatial_absence", "incapacitated": True, **last}]
        self.says = "{is} gone from the world and can do nothing"

    def do_lock(self):
        self.effects = [{"type": "ability_lockout", "mode": "barred", "pick": "seen", **self.lasting("turn")}]
        self.says = "cannot use one ability you have seen it use"

    def do_noteleport(self):
        self.state("minute", {"no_teleport": True})
        self.says = "cannot teleport"

    def do_ground(self):
        self.state("minute", {"flight_disabled": True})
        self.says = "cannot fly"

    def do_reveal(self):
        self.state("minute", {"no_invisible": True, "no_hide": True})
        self.says = "cannot hide or be Invisible"

    def do_expose(self):
        self.state("round", {"attacked_with": "ADVANTAGE"})
        self.says = "{is} attacked with Advantage"

    def do_break(self):
        self.effects = [{"type": "lose_concentration"}]
        self.says = "lose{s} Concentration"

    def do_drain(self):
        amount = self.number("drain")
        self.effects = [{"type": "spend_resource", "resource_id": "cp", "flat": amount}]
        self.says = f"lose{{s}} {amount} Cultivation Point" + "s" * (amount > 1)

    def rolls(self, mode):
        nexts, words = "next" in self.args, [a for a in self.args if a != "next"]
        kind = {"attacks": "attack", "saves": "save", "checks": "check"}[words[0]]
        target = {"kind": kind, **({"next": True} if nexts else {})}
        named = words[1].split(",") if len(words) > 1 else []
        if named or kind == "check":
            target["abilities" if kind == "save" else "checks"] = [n.upper() if n in ABILITIES else n for n in named]
        self.effects = [{"type": mode, "roll_target": target, **self.lasting("round" if kind == "attack" else "minute")}]
        said = join([ABILITIES.get(n, n) for n in named]) + " " if named else ""
        noun = {"attack": "attack roll", "save": "save", "check": "check"}[kind]
        self.says = f"{{has}} {mode.capitalize()} on " + (f"{{its}} next {said}{noun}" if nexts else f"{said}{noun}s")

    def do_weak(self):
        self.rolls("disadvantage")

    def do_sure(self):
        self.rolls("advantage")

    # help
    def do_heal(self):
        roll, said = self.size("heal")
        self.effects = [{"type": "healing", **roll}]
        self.says = f"regain{{s}} {said} Hit Points"

    def do_temp(self):
        roll, said = self.size("temp")
        self.effects = [{"type": "temp_hp", **roll, **self.lasting("minute")}]
        self.says = f"gain{{s}} {said} Temporary Hit Points"

    def do_ward(self):
        roll, said = self.size("ward")
        kinds = self.types()
        self.effects = [{"type": "damage_reduction", **roll, "next": True, **({"damage_types": kinds} if kinds else {}), **self.lasting("minute")}]
        self.says = "take{s} " + f"{said} less damage from the next {join([k.capitalize() for k in kinds]) + ' ' if kinds else ''}harm"

    def do_block(self):
        roll, said = self.size("ward")
        self.effects = [{"type": "damage_modifier", **roll}]
        self.says = f"take{{s}} {said} less of that damage"

    def do_negate(self):
        self.effects = [{"type": "negate_attack"}]
        self.says = "{is} missed by that attack"

    def do_survive(self):
        self.effects = [{"type": "hold_at_1hp", "keep": 1}]
        self.says = "stay{s} at 1 Hit Point instead"

    def do_succeed(self):
        self.effects = [{"type": "set_outcome", "outcome": "success"}]
        self.says = "succeed{s} after all"

    def do_raise(self):
        self.effects = [{"type": "soul_return", "within_rounds": 10, "exhaustion": 1, "hp_formula": "5*pb",
                         **({"shout": "all", "area_ft": self.area} if self.area else {})}]
        self.says = "return{s} to life with 5 times your PB Hit Points and one level of Exhaustion, if {it} died within the last minute"

    def do_ghost(self):
        self.effects = [{"type": "creature_passage", "no_oa": "all", **self.lasting("minute")}]
        self.says = "may walk through creatures without provoking Opportunity Attacks"

    def do_pierce(self):
        kinds = self.types()
        self.effects = [{"type": "target_resistance_ignored", "damage_types": kinds, **self.lasting("minute")}]
        self.says = f"ignore{{s}} Resistance to {join([k.capitalize() for k in kinds])} damage"

    def do_nectar(self):
        amount = self.number("drain")
        self.effects = [{"type": "gain_resource", "resource_id": "resource:core.nectar", "flat": amount}]
        self.says = f"gain{{s}} {amount} Nectar"

    def do_together(self):
        count, kin = int(self.args[0]), (self.args[1:] or [None])[0]
        self.effects = [{"type": "call_together", "count": count, **({"summon": kin} if kin else {})}]
        self.says = f"may let up to {NUMBER[count]} of your other Gun that call {'a ' + kin if kin else 'bodies'} do it at once, each for its own price"

    def do_hurt(self):
        roll, said = self.size("small")
        self.effects = [{"type": "hp_cost", **roll}]
        self.says = f"lose{{s}} {said} Hit Points"

    def do_regen(self):
        roll, said = self.size("regen")
        self.rider("minute", own_turn_start=[{"type": "healing", "applies_to": "target", **roll}])
        self.says = f"regain{{s}} {said} Hit Points at the start of each of {{its}} turns"

    def do_thorns(self):
        effect, said = self.damage("thorns")
        self.rider("minute", received_melee_hit=[{**effect, "applies_to": "attacker"}])
        self.says = f"deal{{s}} {said} damage to whoever hits {{it}} in melee"

    def do_extra(self):
        effect, said = self.damage("extra")
        self.rider("minute", once_per_turn=True, dealt_hit=[effect])
        self.says = f"deal{{s}} {said} damage more with {{its}} first hit each turn"

    def do_ac(self):
        amount = self.number("bonus")
        self.effects = [{"type": "ac_bonus", "amount": amount, **self.lasting("minute")}]
        self.says = f"gain{{s}} +{amount} Armor Class"

    def do_resist(self):
        kinds = self.types()
        self.effects = [{"type": "resistance", "damage_types": kinds, **self.lasting("minute")}]
        self.says = f"{{has}} Resistance to {join([k.capitalize() for k in kinds])} damage"

    def do_immune(self):
        names = [n for word in self.args for n in word.split(",")]
        kinds = [n for n in names if n in TYPES]
        self.effects = [{"type": "immunity", **({"damage_types": kinds} if kinds else {"conditions": names}), **self.lasting("minute")}]
        self.says = f"{{is}} immune to {join([n.capitalize() for n in names])}" + " damage" * bool(kinds)

    def do_cleanse(self):
        names = self.args[0].split(",")
        self.effects = [{"type": "remove_condition", "condition": n} for n in names]
        self.says = f"{{is}} no longer {join([n.capitalize() for n in names], ' or ')}"

    def do_hide(self):
        self.args = ["invisible"]
        self.do_condition()

    def do_veil(self):
        self.state("round", {"attacked_with": "DISADVANTAGE"})
        self.says = "{is} attacked with Disadvantage"

    def do_speed(self):
        feet = self.feet("pace")
        self.effects = [{"type": "speed", "amount": feet, **self.lasting("minute")}]
        self.says = f"gain{{s}} {feet} feet of Speed"

    def do_fly(self):
        feet = self.feet("fly")
        self.effects = [{"type": "general_flight", "speed_ft": feet, "hover": False, **self.lasting("minute")}]
        self.says = f"can fly {feet} feet"

    def way(self, field, said):
        self.state("minute", {}, **{field: "walk"})
        self.says = said

    def do_climb(self):
        self.way("climb_speed_ft", "climb{s} as fast as {it} walk{s}")

    def do_swim(self):
        self.way("swim_speed_ft", "swim{s} as fast as {it} walk{s}")

    def do_burrow(self):
        self.way("burrow_speed_ft", "burrow{s} as fast as {it} walk{s}")

    def do_move(self):
        feet, fly = self.feet("leap"), "fly" in self.args
        self.effects = [{"type": "rider_step", "distance_ft": feet, "now": True, "no_oa": True, "prefer_distance": True, **({"mode": "fly"} if fly else {})}
                        if self.to == "self" else {"type": "movement", "distance_ft": feet, "no_opportunity_attacks": True, "unwilling": False}]
        self.says = f"may {'fly' if fly else 'move'} up to {feet} feet at once without provoking Opportunity Attacks"

    def do_teleport(self):
        feet = self.feet("leap")
        self.effects = [{"type": "teleport", "distance_ft": feet}]
        self.says = f"teleport{{s}} up to {feet} feet"

    def do_swap(self):
        self.effects = [{"type": "swap_places"}]
        self.says = "trade{s} places with you"

    def do_sense(self):
        sense, feet = self.args[0], self.feet("sense")
        self.effects = [{"type": "gain_sense", "sense": sense, "range_ft": feet, **self.lasting("minute")}]
        self.says = f"gain{{s}} {sense.capitalize()} out to {feet} feet"

    def do_read(self):
        facts = self.args[0].split(",")
        self.effects = [{"type": "read_creature", "applies_to": "target", "facts": facts}]
        self.says = f"show{{s}} you {{its}} {join([FACTS[f] for f in facts])}"

    def do_size(self):
        self.effects = [{"type": "size_change", "size": self.args[0].capitalize(), **self.lasting("minute")}]
        self.says = f"{{is}} {self.args[0].capitalize()}"


def sentence(items, subject):
    """"takes 2d8 Fire damage and is pushed 10 feet away from you"; neighbours that last equally long say it once."""
    you, said = subject == "You", []
    for n, item in enumerate(items):
        after = items[n + 1] if n + 1 < len(items) else None
        until = "" if after and after.until == item.until else item.until
        said.append(f"{item.says} {until}".strip())
    return f"{subject} {voiced(join(said), you)}."


def told(items, subject):
    """First what the subject undergoes, then what the keeper gains."""
    other, me = [i for i in items if not i.me], [i for i in items if i.me]
    return " ".join([sentence(other, subject)] * bool(other) + [sentence(me, "You")] * bool(me))


def standing(words, rank, name):
    """A worn Gun: what holds while it is awake, as data of its state."""
    data, said = {"rule": {}}, []
    rule = data["rule"]
    for text in words:
        verb, *args = text.split()
        names = args[0].split(",") if args else []
        if verb == "ac":
            rule["ac"] = int(args[0]) if args else at(TABLE["bonus"], rank)
            said.append(f"+{rule['ac']} Armor Class")
        elif verb == "resist":
            rule["damage_resistances"] = [n.upper() for n in names]
            said.append(f"Resistance to {join([n.capitalize() for n in names])} damage")
        elif verb == "immune":
            rule["condition_immunities"] = names
            said.append(f"immunity to {join([n.capitalize() for n in names])}")
        elif verb == "steady":
            rule["save_against"] = {"mode": "ADVANTAGE", "against": names}
            said.append(f"Advantage on saves against {join([n.replace('_', ' ') for n in names])}")
        elif verb == "saves":
            bonus = at(TABLE["bonus"], rank)
            rule["save_bonus"] = {"bonus": bonus, "abilities": [n.upper() for n in names]}
            said.append(f"+{bonus} on {join([ABILITIES[n] for n in names])} saves")
        elif verb == "skill":
            skill = " ".join(args).replace("_", " ")
            rule.setdefault("check_mode", {})[skill] = "ADVANTAGE"
            said.append(f"Advantage on {skill} checks")
        elif verb == "sense":
            feet = int(args[1]) if len(args) > 1 else at(TABLE["feet"]["sense"], rank)
            rule["senses"] = {args[0]: feet}
            said.append(f"{args[0].capitalize()} out to {feet} feet")
        elif verb == "speed":
            data["speed_delta"] = int(args[0]) if args else at(TABLE["feet"]["pace"], rank)
            said.append(f"{data['speed_delta']} feet more Speed")
        elif verb == "fly":
            data["fly_speed_ft"] = int(args[0]) if args else at(TABLE["feet"]["fly"], rank)
            said.append(f"a Fly Speed of {data['fly_speed_ft']} feet")
        elif verb == "deep":
            data["nectar"] = at(TABLE["deep"], rank)
            said.append(f"{data['nectar']} more maximum Nectar")
        elif verb == "hp":
            data["hp"] = int(args[0])
            said.append(f"{abs(data['hp'])} {'more' if data['hp'] > 0 else 'fewer'} maximum Hit Points")
        elif verb in ("honey", "places"):
            data[verb] = int(args[0])
            said.append(f"{args[0]} more {'maximum Honey' if verb == 'honey' else 'Places'}")
        else:  # climb, swim, burrow
            data[f"{verb}_speed_ft"] = "walk"
            said.append(f"a {verb.capitalize()} Speed equal to your walking Speed")
    return data, said


NUMBER = dict(enumerate("no one two three four five six seven eight nine ten".split()))
PART_OF_ROLE = {"strike": "deal part force", "heavy": "deal part force", "blast": "deal part force", "zone": "slow 10", "call": "deal part bludgeoning",
                "bind": "slow 10", "curse": "weak next attacks", "guard": "me temp part", "heal": "me heal part", "boost": "me temp part",
                "move": "me move 10", "hide": "me move 10", "sense": "noreact", "craft": "me temp part"}


def part(line, rank):
    """What the Gun adds as a supporter, as typed effects and as words: its own, or a small piece of its role in its own element."""
    words = line.get("part")
    if isinstance(words, dict):
        return words["effects"], words["say"]
    if not words:
        words = [PART_OF_ROLE[line["role"]]]
        kind = re.search(r"deal \w+ (\w+)", json.dumps(line))
        if kind and words[0].startswith("deal"):
            words = [f"deal part {kind[1]}"]
    given = [Item(w, rank, "target", line["name"]) for w in words]
    return [e for item in given for e in item.effects], told(given, "The target")


def creature(call, line, rank):
    """A called body: its build gives its numbers."""
    build = TABLE["builds"][call["build"]]
    count = call.get("count") or at(build["count"], rank)
    kind = call.get("type", "bludgeoning")
    body = {"name": call["as"], "creature_type": call.get("kind", "Construct"), "ac": f"{12 + build['ac']}+pb", "hp": at(build["hp"], rank),
            "speed": call.get("speed", build["speed"]), "saves_from_owner": True}
    flies = call.get("fly") and (call["fly"] if type(call["fly"]) is int else 40) or build.get("fly")
    if flies:
        body.update(fly_speed_ft=flies, hover=True)
    if size := call.get("size"):
        body.update(footprint=size, size_category=size)
    for field in ("resist_damage", "immune_damage", "immune_conditions", "vulnerable_damage", "swim_speed_ft", "climb_speed_ft"):
        if field in call:
            body[field] = call[field]
    strikes = ""
    if roll := build["dice"] and at(build["dice"], rank):
        ranged = {"range_ft": call["range"]} if "range" in call else {"reach_ft": call.get("reach", 5)}
        far, = ranged.values()
        riders = [Item(w, rank, "target", line["name"]) for w in call.get("hit", ())]
        blows = at(build["blows"], rank)
        body["attacks"] = [{"name": call.get("strike", "Strike"), "attack_bonus": "atk", "dice": roll, "bonus": 0, "damage_type": kind.upper(),
                            "count_by_cl": {"1": blows}, **ranged,
                            **({"on_hit_effects": [e for r in riders for e in r.effects]} if riders else {})}]
        strikes = (f" {'Each' if count > 1 else 'It'} strikes {'twice' if blows == 2 else 'once'} a turn for {roll} {kind.capitalize()} damage"
                   + (f" within {far} feet" if far > 5 else "") + ".")
        if riders:
            strikes += " On a hit the " + told(riders, "target")
    else:
        body["attacks"] = []
    walks = f"Speed {body['speed']} feet" + (f", Fly Speed {flies} feet" if flies else "") + (f", Swim Speed {call['swim_speed_ft']} feet" if "swim_speed_ft" in call else "")
    beside = line.get("to") == "self"  # a double of yourself splits off where you stand
    hard = [f"Resistance to {join([k.capitalize() for k in call['resist_damage']])} damage"] if "resist_damage" in call else []
    hard += [f"immunity to {join([k.capitalize() for k in call['immune_damage']])} damage"] if "immune_damage" in call else []
    says = (f"{f'{count} bodies appear in free spaces' if count > 1 else 'It appears in a free space'} {'beside you' if beside else 'in range'} for 1 minute: **{call['as']}**, Armor Class {12 + build['ac']} + your PB, "
            f"{body['hp']} Hit Points{' each' if count > 1 else ''}, {walks}{''.join(', ' + h for h in hard)}.{strikes}"
            " One Bonus Action commands everything your Gun have called within 120 feet.")
    summon = {"creature": body, "group": "gun." + line["id"], "count": count, "arrives": "action", "range_ft": 5 if beside else line.get("range", at(TABLE["range"], rank)),
              "command": "bonus_action", "command_range_ft": 120,
              "command_group": "gun", "command_group_name": "What your Gun called", "duration_rounds": 10,
              "choose_visible_space": True, "lifetime": "ends_with_summoner", "kin": call.get("kin", call["build"])}
    return summon, says


def record(line, family):
    """(typed record, printed entry) of one line."""
    rank, name, role = line["rank"], line["name"], line["role"]
    act = line.get("act", "reaction" if "when" in line else "action")
    to = line.get("to", "enemy")
    row = {"name": name, "rank": rank, "activation": {"economy": act}, "effects": [], "cost": []}
    price = line.get("cost", at(TABLE["cost"][role], rank))
    paid = "Honey" if rank > 5 else "Nectar"
    if price and "worn" not in line and "on" not in line:
        row["cost"] = [[{"resource": paid.lower(), "amount": price}]]
    says = []

    def items(words, subject, save=None):
        return [Item(w, rank, subject, name, save, size) for w in words]

    def effects(rows):
        return [e for item in rows for e in item.effects]

    area = line.get("area")
    size = (area if type(area) is int else at(TABLE["radius"], rank)) if area else 0
    around = line.get("around") or area and to in ("self", "ally", "ally_or_self")
    many = line.get("targets")
    count = many if type(many) is int else at(TABLE["targets"], rank) if many else 1
    feet = line.get("range", 5 if line.get("melee") else at(TABLE["range"], rank))
    fights = line.keys() & {"hit", "save", "zone", "do", "call", "worn", "on", "raw"}
    if not fights:
        row["activation"]["economy"] = "passive"
    elif "worn" in line or "on" in line:
        row["activation"]["economy"] = "passive"
        row["cost"] = []
        row.update(range={"kind": "self"}, duration={"kind": "instant"})
        if line.get("worn"):
            row["worn"], gifts = standing(line["worn"], rank, name)
            says.append(f"{'For good you have' if line.get('how') == 'Grown in' else 'While it is awake you have'} {join(gifts)}.")
        for event, words in line.get("on", {}).items():
            rule, when = ON[event]
            done = items(words, "target")
            row["effects"].append({"type": "on_event", **rule, "effects": effects(done)})
            subject = {"struck": "the attacker", "hurt": "the attacker", "missed": "the attacker", "kill": "the dead"}.get(event, "the target")
            text = told(done, subject)
            says.append(f"While it is awake, {when}, " + text[0].lower() + text[1:])
    else:
        who = {"enemy": "enemy", "ally": "ally", "self": "self", "ally_or_self": "ally_or_self"}[to]
        here = "self" if to == "self" and not area else "target"
        if area:
            here = {"enemy": "enemies_in_area", "any": "creatures_in_area"}.get(to, "allies_in_area")
            row["area"] = {"shape": "emanation" if around else "sphere", "size_ft": size}
        row["target"] = {"kind": who, **({"other_ally": True} if to == "ally" else {})}
        row["range"] = {"kind": "self"} if here == "self" or around else {"kind": "feet", "feet": feet}
        row["duration"] = {"kind": "instant"}
        reach = f"within {size} feet of you" if around else f"in a {size}-foot radius"
        one = {"enemy": "one enemy", "ally": "one ally", "self": "you", "ally_or_self": "you or one ally"}[to]
        if area:
            one = f"{'each enemy' if to == 'enemy' else 'everyone on your side'} {reach}"
        elif count > 1:
            one = f"each of up to {count} {'enemies' if to == 'enemy' else 'allies'}"
        it = "You" if to == "self" and not area else {"enemy": "It", "ally": "The ally"}.get(to, "The receiver") if not area else one.capitalize()
        if "when" in line:
            rule, trigger, when = WHEN[line["when"]]
            row["activation"].update(trigger=trigger, **{"classification" if "kinds" in rule else "trigger_reading": rule})
            says.append(when + ":")
            one = "the attacker" if to == "enemy" else "you" if to == "self" else "the ally"
            it = {"self": "You", "ally": "The ally"}.get(to, "The attacker")
        if "hit" in line:
            hits = items(line["hit"], "target")
            kind = "melee" if feet <= 10 else "ranged"
            row["effects"].append({"type": "attack", "applies_to": "target", "attack_kind": f"cultivation_{kind}", "count": 1, "on_hit": effects(hits)})
            says.append(f"Make a {kind} Cultivation Attack against {one}. On a hit " + told(hits, "it"))
        if "save" in line:
            save = line["save"]
            fails, passes = items(line["fail"], "target", save), items(line.get("pass", []), "target", save)
            hurt = any(e["type"] == "damage" for e in effects(fails))
            row["effects"].append({"type": "save", "applies_to": here, "ability": save, "on_fail": effects(fails),
                                   "on_success": [{"type": "half_damage", "applies_to": "target"}] * hurt + effects(passes)})
            says.append(f"{one.capitalize()} makes {"an" if save == "int" else "a"} {ABILITIES[save]} save. On a failure " + told(fails, "it")
                        + (" On a success it takes half damage" + (" only." if not passes else ".") if hurt else "")
                        + (" On a success " + told(passes, "it") if passes else ""))
        if "zone" in line:
            zone = line["zone"]
            inside = items(zone.get("do", []), "target")
            trigger = [{"on": zone.get("when", ["enter", "start"]), "who": "enemy" if to == "enemy" else "ally", "effects": effects(inside)}] if inside else []
            if save := zone.get("save"):
                inside = items(zone["do"], "target", save)
                trigger[0]["effects"] = [{"type": "save", "applies_to": "target", "ability": save, "on_fail": effects(inside), "on_success": []}]
            row["area"] = {"shape": "sphere", "size_ft": size or at(TABLE["radius"], rank)}
            row["duration"] = {"kind": "minutes", "amount": 1}
            row["effects"].append({"type": "zone", "applies_to": "creatures_in_area", "name": name, "duration": "one_minute", "triggers": trigger,
                                   **({"difficult_terrain": True} if zone.get("rough") else {}), **({"obscured": zone["fog"]} if "fog" in zone else {})})
            text = f"Fill a {row['area']['size_ft']}-foot radius in range for 1 minute."
            text += " It is Difficult Terrain." * bool(zone.get("rough")) + (f" It is {'heavily' if zone['fog'] == 'heavy' else 'lightly'} obscured." if "fog" in zone else "")
            if inside:
                moments = " or ".join({"enter": "enters it", "start": "starts its turn there", "end": "ends its turn there"}[w] for w in trigger[0]["on"])
                whom = "An enemy" if to == "enemy" else "An ally"
                text += f" {whom} that {moments} " + (f"makes {"an" if save == "int" else "a"} {ABILITIES[save]} save. On a failure " if save else "")
                told_ = told(inside, "it")
                text += told_ if save else told_.removeprefix("it ")
            says.append(text)
        if "do" in line:
            done = items(line["do"], here)
            row["effects"] += effects(done)
            says.append(told(done, it if "hit" in line or "save" in line or "when" in line else one.capitalize()))
        if "call" in line:
            row["activation"]["summon"], text = creature(line["call"], line, rank)
            row["target"] = {"kind": "self"}
            says.append(text)
        if "raw" in line:
            row = {**row, **line["raw"], "effects": row["effects"] + line["raw"].get("effects", [])}
        if kin := line.get("gather"):  # the called bodies are the price: everything is rolled once for each of them
            row["effects"] = [{"type": "gather", "summon": kin, "effects": row["effects"]}]
            row["activation"]["needs"] = ["with command " + kin]
            says.insert(0, f"Every {kin} your Gun have called within 120 feet of you comes together and is used up. Roll all dice of this move once for each of them.")
        if whom := line.get("command"):  # what stands already strikes at once
            row["effects"].append({"type": "on_summon", "summon": whom, "all": True, "act": "attack0", "at": "first"})
            row["activation"]["needs"] = ["with command " + whom]
        if "say" in line:  # what no word of LINES.md says
            says.append(line["say"])
        if line.get("body"):  # one dead body at a time
            row["tags"] = ["Undead Body"]
            row["effects"].insert(0, {"type": "end_effect", "applies_to": "self", "select": "any", "count": "all", "words": ["undead body"]})
            says.append("You have one undead body at a time: a new one ends the old.")
        if count > 1:
            row["effects"] = [{"type": "extra_targets", "applies_to": "target", "count": count, "range_ft": feet,
                               **({"who": "hostile", "prefer": "all_hostile"} if to == "enemy" else {"who": "ally", "prefer": "all"}), "effects": row["effects"]}]
    limit = line.get("uses") or ("scene" if rank >= TABLE["scene"].get(role, 10) and row["activation"]["economy"] != "passive" else "")
    if limit:
        row["use_limit"] = {"turn": "once per turn", "scene": "once per scene", "twice": "twice per scene", "rest": "once per long rest"}[limit]
    how = line.get("how") or ("Worn" if "worn" in line or "on" in line else "Waiting" if "when" in line else "Called")
    economy = {"action": "**Action**", "bonus_action": "**Bonus Action**", "reaction": "**Reaction**", "no_action": "**No Action**"}.get(row["activation"]["economy"], "")
    if how == "Spent" and economy:
        says.insert(0, "The Gun dies.")
    if "outside" in line:
        says.append(line["outside"])
    if not fights:
        economy = "*Outside fights.*" + (f" **Cost:** {price} {paid}." if price else "")
    elif economy:
        economy += " | **Range:** " + ("Self" if row["range"]["kind"] == "self" else f"{row['range']['feet']} ft")
        economy += f" | **Cost:** {price} {paid}." if price else "."
    text = " ".join([economy, *says] if economy else says) + {"once per scene": " Once per scene.", "twice per scene": " Twice per scene.",
                                                              "once per long rest": " Once per Long Rest.", "once per turn": " Once per turn."}.get(row.get("use_limit"), "")
    effects_given, part_text = part(line, rank)
    shelf = {"name": name, "family": family, "rank": rank, "since": rank, "manner": how, "part": effects_given, "part_text": part_text,
             "eats": line["eats"].rstrip("."), "look": line["look"], **{k: line[k] for k in ("unique", "access", "refills") if k in line}, **({"next": ID + line["next"]} if "next" in line else {}),
             **{k: row["worn"].pop(k) for k in ("nectar", "honey", "places", "hp") if k in row.get("worn", ())}}
    entry = (f"### {heading(shelf)}\n{line['look']}\n**Eats:** {shelf['eats']}.\n"
             f"**Part:** {part_text}\n\n**{how}.** {text}\n")
    return row, shelf, text, entry


def heading(shelf):
    return f"{shelf['name']}   *({shelf['family']}, rank {shelf['rank']})*"


def pages():
    """Every page file: (slug, its family row, its lines)."""
    for path in sorted(LINES.glob("*.jsonl")):
        head, *lines = (json.loads(row) for row in path.read_text(encoding="utf-8").splitlines() if row.strip())
        yield path.stem, head, sorted(lines, key=lambda row: (row["rank"], row["name"]))


def breeds(slug, kind, page, calls, named):
    """A kind of the first book and its breeds, each with the words printed for it. `named`: {name: id} of those kinds."""
    words = re.search(rf"(?ms)^### {re.escape(kind['name'])}   .*?(?=^##|\Z)", page)[0]
    look, call = words.split("\n", 1)[1].split("\n\n")[:2]
    look, food = look.split("\n**Eats:** ")
    part_text, _, recipe = food.split("**Part:** ")[1].partition("\n**Recipe:** ")
    made = [named[name] for name in re.findall(r"([A-Z][\w' -]+) \(rank", recipe)]
    shared = {"family": kind["family"], "since": kind["rank"], "part": kind["part"], "part_text": part_text.strip(),
              "eats": food.split(" **Found:**")[0].split("\n")[0].rstrip("."), "look": look, **({"access": kind["access"]} if "access" in kind else {})}
    yield ID + slug, {"name": kind["name"], "rank": kind["rank"], "manner": kind["manner"], **shared, **({"made": made} if made else {})}, re.sub(r"^\*\*.+?\*\* \*\(.+?\)\* ", "", call)
    for short in kind["breeds"]:
        key = f"{ID}{slug}.{short}"
        own = calls[key]
        line = next(row for row in words.splitlines() if row.startswith(f"- **{own['name']}**"))
        manner = ("Spent" if kind["manner"] == "Spent" else "Worn" if "worn" in own else "Waiting" if own["activation"]["economy"] == "reaction"
                  else "Set out" if any(e["type"] == "zone" for e in own["effects"]) else "Called")
        yield key, {"name": f"{kind['name']} · {own['name']}", "rank": own["rank"], "manner": manner, "breed": kind["name"], **shared}, \
            re.sub(r"^- \*\*.+?\*\* \*\(.+?\)\* ", "", line)


def needed(need, shelves, calls):
    """A Gun by its id, or a number of them by family or by what they call: which Gun answer, and how the book says it."""
    if isinstance(need, str):
        return {"count": 1, "of": [ID + need], "say": shelves[ID + need]["name"]}
    count = need["count"]
    if "of" in need:
        of = [ID + key for key in need["of"]]
        return {"count": count, "of": of, "say": f"{NUMBER[count]} of {join([shelves[key]['name'] for key in of], ' or ')}"}
    if "family" in need:
        of, said = [key for key, shelf in shelves.items() if shelf["family"] == need["family"]], f"{need['family']} Gun"
    else:
        of, said = [key for key in shelves if calls[key]["activation"].get("summon", {}).get("kin") == need["kin"]], f"{need['kin']} Gun"
    return {"count": count, "of": sorted(of), "say": f"{NUMBER[count]} different {said}" if count > 1 else f"any {said}"}


def written(shelves, calls):
    """The moves of the book that ask for particular Gun, and their page."""
    moves = {}
    page = ("## Written Moves\n\nSome moves are older than any keeper alive. Whoever owns the Gun that such a move names, all awake, may set it "
            "among their Joined Moves. It takes one place there and works once per scene. Nobody has to invent it, and nobody can change it.\n")
    for line in json.loads((LINES / "moves.json").read_bytes()):
        needs = [needed(need, shelves, calls) for need in line["needs"]]
        row, _, text, _ = record({**line, "look": "", "eats": "", "uses": "scene"}, "")
        said = join([need["say"] for need in needs])
        moves[line["id"]] = {"name": line["name"], "rank": line["rank"], "job": line["job"], "look": line["look"], "needs": needs, "needs_text": said, "record": row, "text": text}
        page += f"\n### {line['name']}   *(rank {line['rank']})*\n{line['look']}\n**Needs:** {said}.\n\n{text}\n"
    return moves, page


def build():
    """Print the single Gun of every page, pin the pages, and give ({id: record} of the lines, {id: shelf row}, {id: printed words},
    {id: (page, heading)}, {id: written move})."""
    kinds = json.loads((LINES / "kinds.json").read_bytes())
    calls = {key: row for path in (LINES.parent / "abilities").glob("gun_*.json") for key, row in json.loads(path.read_bytes()).items()}
    recipes = json.loads((LINES / "recipes.json").read_bytes())
    names = {line["id"]: line["name"] for _, _, lines in pages() for line in lines}
    records, shelves, texts, places, pins = {}, {}, {}, {}, {}
    for page, head, lines in pages():
        path = APP / "authority/bible" / BOOK / f"{page}.md"
        text = path.read_text(encoding="utf-8").partition(SINGLE)[0].rstrip("\n") + "\n"
        for slug, kind in kinds.items():
            if kind["family"] == head["family"]:
                for key, shelf, said in breeds(slug, kind, text, calls, {row["name"]: ID + slug for slug, row in kinds.items()}):
                    shelves[key], texts[key], places[key] = shelf, said, (f"{BOOK}/{page}.md", heading(kind))
        text += SINGLE if lines else ""
        for line in lines:
            key = ID + line["id"]
            if key in shelves:
                raise ValueError(f"{key} is written twice")
            records[key], shelves[key], texts[key], entry = record(line, head["family"])
            places[key] = f"{BOOK}/{page}.md", heading(shelves[key])
            text += "\n" + entry
            if made := recipes.get(line["id"]):
                shelves[key]["made"] = [ID + of for of in made]
                text += f"**Recipe:** {join([(NUMBER[n] + ' ') * (n > 1) + names[of] for of, n in Counter(made).items()] + ["a fitting material"])}.\n"
        path.write_text(text, encoding="utf-8")
        pins[f"{BOOK}/{page}.md"] = hashlib.sha256(text.encode()).hexdigest()
    moves, text = written(shelves, {**calls, **records})
    (APP / "authority/bible" / BOOK / "written_moves.md").write_text(text, encoding="utf-8")
    pins[f"{BOOK}/written_moves.md"] = hashlib.sha256(text.encode()).hexdigest()
    pin = APP / "authority/bible/PIN.txt"
    top, *rows = pin.read_text(encoding="utf-8").splitlines()
    others = {name: sha for sha, name in (row.split("  ", 1) for row in rows) if (pin.parent / name).exists()}
    pin.write_text("\n".join([top, *(f"{sha}  {name}" for name, sha in sorted({**others, **pins}.items()))]) + "\n", encoding="utf-8")
    if lost := {row["next"] for row in shelves.values() if "next" in row} - shelves.keys():
        raise ValueError(f"No Gun of this id to grow into: {sorted(lost)}")
    return records, shelves, texts, places, moves
