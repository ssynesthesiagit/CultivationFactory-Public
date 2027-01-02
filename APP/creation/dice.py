"""Sensible choices without an AI, for whatever a draft leaves open."""
from __future__ import annotations

import random
from collections import Counter
from typing import Any

from character_creation import feature_choices
from combat import manuals
from combat.factory_compiler import aspect_weapons
from combat.realm_bands import REALMS
from combat.table_advance import default_spread
from creation_training_authority import CREATION_TRAINING_MAX_PER_CL as TRAINING_LIMIT
from factory_authoring import names, path_access, treasure_catalog

from . import gun
from .menus import JOBS, jobs, stills
from .rows import ABILITIES, SKILL_ABILITY, numbers

EXTRA = {"supporting": (1, 3), "heroic": (2, 5), "rival/boss": (TRAINING_LIMIT, TRAINING_LIMIT)}


class Dice:
    def __init__(self, seed: Any = None) -> None:
        self.random = random.Random(seed)

    def one(self, options: list[dict[str, Any]], weight: Any = lambda row: 1.0) -> dict[str, Any]:
        return self.random.choices(options, [weight(row) for row in options])[0]

    @staticmethod
    def start(rules: Any, draft: dict[str, Any]) -> dict[str, Any]:
        """A Method the player chose first names the Paths it teaches."""
        choices = draft["choices"]
        if choices.get("path") or not choices.get("method"):
            return draft
        taught = next(row["paths"] for row in rules.menus.methods if row["id"] == choices["method"][0])
        return {**draft, "choices": {**choices, "path": list(taught)}}

    def pick(self, walk: Any, name: str, options: list[dict[str, Any]], needs: int, optional: bool) -> list[str]:
        """``needs`` different options for this slot, the fitting ones more often."""
        if name == "people":
            return [options[0]["id"]]  # Human; another people is the player's own choice
        if optional:
            needs = self.found(walk.level) if name == "manuals" else self.extra(walk, int(name.partition(":")[2])) if name.startswith("more_gun:") else 0 if name in ("wielded", "second_path", "versions", "core", "hunger", "treasure_weapon_grade", "treasure_armor_grade") or name.startswith("raise:") else 1
        if name == "treasure_weapon":  # a weapon the character cannot handle is no treasure
            options = [row for row in options if row["group"].startswith("Suits")]
        kind = name.split(":")[0]
        weigh = getattr(self, f"_{kind}", None)
        picked: list[str] = []
        while options and len(picked) < needs:
            row = self.one(options, (lambda option: weigh(walk, name, option)) if weigh else lambda option: 1.0)
            picked.append(row["id"])
            # The two +1 of a score rise go to different abilities; two picks of a list are never the same.
            options = [option for option in options if option["id"] != row["id"]]
            if ":" in row["id"]:
                options = [option for option in options if option["id"][-1] == row["id"][-1] and option["id"][:3] != row["id"][:3]]
        return picked

    def found(self, level: int) -> int:
        """How many manuals came to somebody on the way to this level."""
        return sum(self.random.randint(1, 6) for _ in range(manuals.dice(level)))

    @staticmethod
    def forged(level: int) -> int:
        """One Forged Technique per Realm from Foundation on, as long as there are jobs for them."""
        return sum(level >= cl for name, cl in REALMS if name != "Mortal")

    # How well an option fits, by slot. Every option a walk hands over is legal.

    def _path(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        aspects = [key for slot in ("aspect", *(f"training:{cl}" for cl in range(1, walk.level + 1))) for key in walk.wanted.get(slot, []) if key in path_access.access()]
        return 0.001 + all(path_access.can_learn(key, [option["id"]], taught=key in walk.wanted.get("aspect", ())) for key in aspects)

    def _key(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        return 4.0 ** walk.scores.get(option["id"], 0)

    def _raise(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        return float(option["id"])

    def _method(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """A Narrow Channel takes a low level's whole pool."""
        return 1e-6 if option["narrow"] and walk.level < 5 else 1.0

    @staticmethod
    def lacks(walk: Any) -> list[str]:
        """The jobs of a fight that nothing the character has does yet (creation/menus.py JOBS)."""
        known = [*walk.features, *walk.have["talents"]]
        done = {job for key in known for job in jobs(key)}
        return [job for job in JOBS if job not in done]

    def _aspect(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """The Aspects the Subpaths print beside those the character has, the main one above all."""
        first = [walk.menus.talents[key]["aspect"] for key in walk.wanted.get("aspect_talent", []) if key in walk.menus.talents and "aspect_talent" in self.held(walk)]
        if name == "aspect" and first:  # the first talent belongs to the first Aspect
            return 1.0 if option["id"] in first else 1e-9
        primary = set(path_access.access()[option["id"]]["primary"]) & set(walk.have["paths"])
        if option["id"] in self.needed(walk):
            return 1000.0
        if option["id"] in walk.have["aspects"]:
            return 6.0
        beside, main = walk.menus.beside, walk.choices.get("aspect", [])
        near = sum(beside[key][option["id"]] for key in [*walk.have["aspects"], *main, *main]) + sum(walk.menus.named[path_id][option["id"]] for path_id in walk.have["paths"]) / 10
        near += sum(1 / len(path_access.PATHS[path_id]["primary"]) for path_id in primary)  # the few Aspects that Chakra has to itself come often
        if name != "aspect":  # one learned later may do what the first ones cannot
            taught = {job for key in walk.menus.talents_of.get(option["id"], ()) if walk.menus.talents[key]["minimum"] <= walk.level for job in jobs(key)}
            near = (0.1 + near) * 4.0 ** len(taught & set(self.lacks(walk)))
        return (4.0 if primary else 1.0) * (0.02 + near)

    @staticmethod
    def held(walk: Any) -> list[str]:
        """The choices of the draft that bind a new Aspect; while the Dao itself is rolled anew, the kept ones."""
        return [name for name in walk.wanted if "arts" in walk.fills or name in walk.draft["kept"]]

    def needed(self, walk: Any) -> set[str]:
        """The Aspects of talents the player already chose for later."""
        chosen = {walk.menus.talents[key]["aspect"] for name in self.held(walk) for key in walk.wanted[name] if key in walk.menus.talents}
        return chosen - walk.have["aspects"]

    def _background(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        keys = {walk.choices[f"key:{path_id}"][0] for path_id in walk.have["paths"]}
        wanted = walk.wanted.get("background_talent", [])
        if wanted:
            return 0.001 + any(row["background_talent_choice_id"] in wanted for row in walk.menus.routes(option["id"]))
        beside, main = walk.menus.beside, (walk.choices.get("aspect") or walk.wanted.get("aspect") or [""])[0]
        near = max(4 if row["canonical_aspect_id"] == main else beside[main][row["canonical_aspect_id"]] for row in walk.menus.routes(option["id"]))
        return (4.0 if keys & set(walk.menus.background_abilities(option["id"])) else 1.0) * (1.0 + 2 * near)

    def _ability(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """The key ability, then Constitution or Dexterity; a score the character does not use only when nothing else is offered."""
        keys = [walk.choices[f"key:{path_id}"][0] for path_id in walk.have["paths"]]
        return 1000.0 if option["id"][:3] in keys else 60.0 if option["id"][:3] in ("CON", "DEX") else 1e-6

    _background_ability = _rise_ability = _ability

    @staticmethod
    def hand(walk: Any, properties: str) -> int:
        """The score a weapon with these properties is used with."""
        near, far = walk.scores["STR"], walk.scores["DEX"]
        return max(near, far) if "Finesse" in properties else far if "Ammunition" in properties else near

    def _kit(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        if option.get("line") and ":" in name:
            return 1.5 ** (self.hand(walk, option["line"]) - 10) * (1.0 if option["name"] not in walk.armed or "Light" in option["line"] else 1e-6)
        return float(option["id"] != "option_b")

    def _treasure_weapon(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        return 1.5 ** (self.hand(walk, option["line"]) - 10)

    @staticmethod
    def main(walk: Any, option: dict[str, Any]) -> bool:
        """Whether an art is one of the character's first Aspect."""
        return option["group"] == walk.menus.names.get(walk.choices.get("aspect", [""])[0])

    def _pick(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        return 100.0 if option["id"].upper() in {walk.choices[f"key:{path_id}"][0] for path_id in walk.have["paths"]} else 1.0

    def graded(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """The finer treasures more often, those made for the character's Aspects, and what mortals make as seldom as other goods for copper."""
        if "price" in option:
            return 1.5 ** (self.hand(walk, option["line"]) - 10) if option["group"] == "Weapons" else 0.02
        made_for = set(walk.menus.treasures[option["id"]].get("aspect_influences") or ()) & {path_access.access()[key]["name"] for key in walk.have["aspects"]}
        return {"Mortal": 0.02, "Spiritual": 3.0, "Saint": 9.0, "Sovereign": 27.0, "Imperial": 81.0}[option["group"]] * (10.0 if made_for else 1.0) * 10.0 ** len(set(jobs(option["id"])) & set(self.lacks(walk)))

    @staticmethod
    def worth(rows: list[dict[str, Any]], kind: str, purse: float, left: float) -> list[str]:
        """What is left goes into goods worth a good part of the whole purse: a few fine things, not many trifles."""
        key, price = treasure_catalog.GOODS[kind]
        return [row[key] for row in rows if purse / 20 <= row[price] <= left]

    def wonders(self, walk: Any, plan: dict[str, Any], chosen: list[str], supplies: list[str], slots: int) -> list[str]:
        """The best treasure for the key ability that the purse pays for, then others that can be worn and attuned beside it.
        After the first a tenth stays for supplies, unless the player chose them already."""
        mine = [treasure_catalog.goods("wondrous")[key] for key in chosen]
        slots -= sum(row["attunement_slots"] for row in mine)
        worn, raises = [row["body_slot"] for row in mine], lambda row: (row.get("ability_enhancement") or {}).get("ability")
        raised = {raises(row) for row in mine} - {None}
        rows = [row for row in treasure_catalog.wondrous_options(plan, chosen, supplies) if row["attunement_slots"] <= slots and raises(row) not in raised and not stills(row["treasure_id"])
                and (not row["body_slot"] or worn.count(row["body_slot"]) < 1 + (row["body_slot"] == "Fingers"))]
        key = [row for row in rows if raises(row) == walk.choices[f"key:{walk.have['paths'][0]}"][0]]
        if key:
            return [max(key, key=lambda row: row["value_gt"])["treasure_id"]]
        spare = plan["purse_gt"] / 10 if chosen and not supplies else 0
        return self.worth(rows, "wondrous", treasure_catalog.left_gt(plan, [], supplies), treasure_catalog.left_gt(plan, chosen, supplies) - spare)

    def supplies(self, plan: dict[str, Any], wonders: list[str], chosen: list[str]) -> list[str]:
        return self.worth(treasure_catalog.consumable_options(plan, chosen, wonders), "consumables", treasure_catalog.left_gt(plan, wonders, []), treasure_catalog.left_gt(plan, wonders, chosen))

    def _subpath(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        return (6.0 if option["group"] == "Open" else 1.0) * (0.2 + len(walk.menus.subpath_aspects[option["id"]] & walk.have["aspects"]))

    def _skills(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """What an Aspect will train the character in is left to the Aspect."""
        chosen = {name for key, picks in walk.wanted.items() if key.startswith("pick:") for name in feature_choices.trainings({key[5:]: picks})}
        return 1e-6 if option["id"] in chosen else 1.3 ** walk.scores[SKILL_ABILITY[option["id"]]]

    def _rise(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        if option["id"] in walk.menus.talents:
            return 20.0 if self.main(walk, walk.menus.talents[option["id"]]["option"]) else 4.0
        if ":" not in option["id"]:
            keys = {walk.choices[f"key:{path_id}"][0] for path_id in walk.have["paths"]}
            return 5.0 if keys & set((walk.menus.insight_rise(option["id"]) or {}).get("allowed_abilities", ())) else 1.0
        return self._ability(walk, name, option)

    def _talent(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """Mostly the first Aspect's; higher arts first, attacks until there are a few, and what the character lacks; few that take turns with each other."""
        row = walk.menus.talents[option["id"]]
        known = [walk.menus.talents[key] for key in walk.have["talents"] if key in walk.menus.talents]
        have = [one["option"]["does"] for one in known]
        attacks = have.count("Attack")
        fit = (1.0 + row["minimum"] / 4) * (12.0 if self.main(walk, option) else 1.0)
        if option["does"] == "Attack":
            fit *= 6.0 if attacks < 2 else 1.5
        elif option["does"] not in have:
            fit *= 2.0
        fit *= 5.0 ** len(set(jobs(option["id"])) & set(self.lacks(walk)))
        if row["kind"] and sum(one["kind"] == row["kind"] for one in known) >= 2:
            fit *= 0.01
        return fit

    _aspect_talent = _bonus = _gift = _talent

    def _gun(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """The highest rank, of the families of their mountain and those they have most of, for a job that no Gun of theirs does yet."""
        if getattr(walk, "lacked", (None,))[0] != len(walk.have["talents"]):
            walk.lacked = len(walk.have["talents"]), {*self.lacks(walk)}, Counter(gun.KINDS[key]["family"] for key in walk.have["talents"] if key in gun.KINDS)
        fit = 3.0 ** option["rank"] * (1 + walk.lacked[2][option["group"]] + 9 * self.bred(walk, option["group"])) ** 2
        return fit * (3.0 if walk.lacked[1].intersection(option["jobs"]) else 1.0) if option["jobs"] else fit / 8

    _more_gun = _clan_gun = _immortal_gun = _second_heart = _gun

    def _heart(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """One that hurts, as strong as this keeper can hold it, and rather one their clan breeds."""
        return 30.0 ** option["rank"] * (1.0 if gun.duty(option["id"]) == "hurt" else 1e-6) * (1 + 9 * self.bred(walk, option["group"])) ** 2

    def _clan_families(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """The family of the Heart Gun is one of them."""
        return 100.0 if option["id"] in {gun.KINDS[key]["family"] for key in walk.choices["heart"]} else 1.0

    @staticmethod
    def bred(walk: Any, family: str) -> bool:
        """Whether the mountains of their clan breed this family."""
        clan = {*(walk.wanted.get("clan_families") or walk.choices.get("clan_families", ()))}
        return any(family in home and clan.intersection(home) for home in gun.INDEX["mountains"].values())

    def _manuals(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """Mostly on the Aspects it follows and those that go with them, and rather those written for its level."""
        main = walk.choices.get("aspect", [""])[0]
        return (1.0 + option["cl"] / 4) * max(12.0 if way == main else 8.0 if way in walk.have["aspects"] else 0.02 + walk.menus.beside[main][way]
                                              for way in manuals.ways(manuals.books()[option["id"]]))

    def _study(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        """What it can do with the weapon it fights with, and cannot do yet."""
        row = manuals.techniques()[option["id"]]
        if row["aspect"] in aspect_weapons() and row["aspect"] not in walk.have["aspects"]:
            return 0.01
        return (1.0 + option["cl"] / 4) * (0.05 if {row["base"], *row.get("with", ())} <= walk.have["talents"] else 1.0)

    def _versions(self, walk: Any, name: str, option: dict[str, Any]) -> float:
        return 12.0 if self.main(walk, option) else 1.0

    # ------------------------------------------------------------------ the few that are not a plain list

    def rise(self, walk: Any, scores: dict[str, int], open_ids: list[str]) -> str:
        """Which kind of rise: an Insight, +2 to one ability, or +1 to two when that makes a key ability even."""
        insights = [key for key in open_ids if ":" not in key]
        if insights and self.random.random() < 0.4:
            return insights[0]
        keys = [walk.choices[f"key:{path_id}"][0] for path_id in walk.have["paths"]]
        uneven = any(scores.get(key, 0) % 2 for key in keys) if scores else self.random.random() < 0.4
        return ":1" if uneven or not any(key.endswith(":2") for key in open_ids) else ":2"

    def scores(self, walk: Any) -> dict[str, int]:
        """The best spread of 27 points for the character's key abilities, around the scores the player chose; those rise only for what is left then."""
        kept = numbers(walk.wanted.get("scores", []))
        keys = [walk.choices[f"key:{path_id}"][0] for path_id in walk.have["paths"]]
        order = list(dict.fromkeys(keys + [name for name in default_spread(keys[0]) if name != "STR"] + ["STR"]))
        if kept:
            return self._around(kept, order)
        return dict(zip(order, (15, 14, 13, 12, 10, 8)))

    @staticmethod
    def _around(kept: dict[str, int], order: list[str]) -> dict[str, int]:
        from .walk import BUDGET, POINTS

        scores = {name: kept.get(name, 8) for name in ABILITIES}
        for free in ([name for name in order if name not in kept], order):
            rising = True
            while rising:
                rising = False
                for name in free:
                    if scores[name] < 15 and sum(POINTS[value] for value in {**scores, name: scores[name] + 1}.values()) <= BUDGET:
                        scores[name] += 1
                        rising = True
        return scores

    def extra(self, walk: Any, cl: int) -> int:
        """How many extra arts this level brings, by the power chosen."""
        if not hasattr(walk, "extras"):
            walk.extras = {}
        return walk.extras.setdefault(cl, self.random.randint(*EXTRA[walk.draft["power"]]))

    def train(self, walk: Any, cl: int) -> str | None:
        """One extra art, mostly of the known Aspects: beside the first there are at most three more, unless the arts run
        out. One talent stays open for the level itself."""
        known, needed = len(walk.have["aspects"]), self.needed(walk)
        aspects = [row for row in walk.menus.aspects if walk.why_aspect(row["id"]) is None]
        talents = [walk.menus.talents[key]["option"] for key in walk.near() if walk.why_talent(key) is None]
        if aspects and (len(talents) < 2 or needed & {row["id"] for row in aspects} or known < 2 + (cl >= 3) + (cl >= 9) and self.random.random() < 0.4):
            return self.one(aspects, lambda row: self._aspect(walk, "", row))["id"]
        return self.one(talents, lambda row: self._talent(walk, "", row))["id"] if talents else None

    def person(self, draft: dict[str, Any], menus: Any) -> None:
        """A name and a one-line idea when the player gave none."""
        choices = draft["choices"]
        aspects = [menus.names[key] for key in choices.get("aspect", [])]
        if path_access.gun_only(choices.get("path")):
            aspects = ["Gun Path"]
        if not draft.get("name"):
            draft["name"] = names.generate(str(self.random.random()), themes=names.themes_for(aspects))["name"]
        story = draft.setdefault("story", {})
        if not story.get("concept") and "background" in choices:
            story["concept"] = draft.get("idea") or f"{menus.names[choices['background'][0]]} who follows the {', '.join(aspects)}"
