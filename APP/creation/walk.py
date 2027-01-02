"""Walk through a draft once, in the order a character grows: what each step offers, what is chosen, what is missing.

/look walks to show the choices; /fill walks with dice, which take a legal option wherever a choice is open.
"""
from __future__ import annotations

from functools import cache
from typing import Any, Callable, Iterable

import path_keys
from character_creation import acquisition_choices, feature_choices
from combat import aspect_versions, manuals, table_advance, table_foundation, table_growth
from combat.realm_bands import TOP
from combat.resource_labels import resource_name
from combat.table_levelup import source
from creation_training_authority import CREATION_TRAINING_MAX_PER_CL as TRAINING_LIMIT
from creatures import peoples
from factory_authoring import path_access, treasure_armor, treasure_catalog, treasure_weapons
from factory_authoring.starting_kits import choice_menus, deterministic_kit_coin_cc, highest_path, item_definition, kit_places
from non_aspect_authority.foundation_mechanics import verified_foundation_records
from proficiency_bonus import ability_cap, proficiency_bonus
from stage2.ability_changes import ability_change_rule, published_path_records

from . import gun
from .dice import Dice
from .menus import SCORE_RISES, gold, kit_label, treasure_rows, weapon_line
from .rows import ABILITIES, numbers, path_level

CHAPTERS = (("idea", "Idea"), ("path", "Path"), ("dao", "Dao"), ("origin", "Origin"), ("body", "Body"), ("arts", "Arts"), ("gear", "Gear"), ("person", "Person"))
POINTS = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
BUDGET = 27
RISE_LEVELS = ability_change_rule([])["allowed_cls"]
INWARD = ("An Aspect teaches you its base arts at once, and opens the rest of its arts to you. A Body Refiner's Qi stays in the body: arts that others "
          "send out work by touch or around you, and most Aspects strengthen your body in return.")
VERSIONS = "A version changes one of your Aspects: you give something up and gain something for it. Each Aspect has one at most, and it stays."

Option = dict[str, Any]
Why = Callable[[str], str | None]


def sentence(reasons: list[str]) -> str:
    words = "; ".join(dict.fromkeys(reason.removeprefix("GM: ") for reason in reasons)).rstrip(".")
    return words[:1].upper() + words[1:] + "."


def level_features(rules: Any, paths: list[str], subpaths: list[str], cl: int) -> list[dict[str, str]]:
    """The Path and Subpath features gained at this level, by id and name."""
    rows = []
    for entry in path_level(rules, {"path": paths}, cl):
        by_id = {row["canonical_id"]: row for row in published_path_records()[entry["path_id"]]["compatibility"]["factory"]["stage2_authority"]["features"]}
        rows += [by_id[key] for key in entry["automatic_feature_record_ids"]]
    rows += [{"canonical_id": key, "display_name": rule["name"]} for key, rule in feature_choices.contracts().items()
             if rule.get("wheel_cl") == cl and key.partition(".feature.")[0] in paths]
    for key in subpaths:
        rows += [row for row in source().subpaths[key]["feature_progression"] if row["granted_at_cl"] == cl]
    return [{"canonical_id": row["canonical_id"], "display_name": row["display_name"]} for row in rows]


def risen(stood: dict[str, int], paths: list[str], cl: int, climbs: bool, choices: dict[str, list[str]]) -> dict[str, range]:
    """The levels each Path passes with a level of the character (``climbs``: a new one). Each comes as far as was chosen for it.
    Without a choice those that stand at the top rise with the character, a new Path begins at 1, and one that stands lower stays."""
    def to(path_id: str, at: int) -> int:
        chosen = choices.get(f"raise:{path_id}")
        return min(cl, int(chosen[0])) if chosen else cl if climbs and at == cl - 1 else max(at, 1)

    return {path_id: range(at + 1, to(path_id, at) + 1) for path_id in paths for at in (stood.get(path_id, 0),)}


class Walk:
    def __init__(self, rules: Any, menus: Any, draft: dict[str, Any], dice: Any = None, fills: list[str] | None = None, finished: Iterable[str] = (), quiet: bool = False) -> None:
        self.rules, self.menus, self.draft, self.dice = rules, menus, draft, dice
        self.quiet = quiet or bool(dice)  # nobody reads the options of this walk, only what it chose
        self.fills = fills or [key for key, _ in CHAPTERS]
        self.finished = set(finished)  # chapters in which the dice add nothing that need not be there
        self.level, self.wanted = draft["level"], draft["choices"]
        self.choices: dict[str, list[str]] = {}
        self.assumed: dict[str, list[str]] = {}  # what the sheet reckons with where a choice is still open
        self.chapters: dict[str, list[dict[str, Any]]] = {key: [] for key, _ in CHAPTERS}
        self.missing: list[str] = []
        self.dropped: list[dict[str, str]] = []
        self.opens: dict[str, int] = {}  # the level from which this character may take an Aspect, talent or Insight
        self.have: dict[str, Any] = {"cl": 1, "pb": 2, "paths": [], "aspects": set(), "talents": set()}
        self.brought: list[str] = []  # the Aspect and the talent of the Background
        self.insights: list[str] = []
        self.subpaths: list[str] = []
        self.features: list[str] = []  # what its Paths and Subpaths have taught it
        self.stood: dict[str, int] = {}  # the level of each Path
        self.scores = numbers(self.wanted.get("scores", []))
        self.shelves: dict[str, dict[str, dict[str, Any]]] = {}  # the treasures and supplies out of reach, and why
        self.built: dict[str, dict[str, str]] = {}
        self.taught: dict[str, list[str]] = {}
        self.forms: dict[str, list[str]] = {}  # by Aspect: the picked form of it, or those that are open
        self.armed: set[str] = set()  # what the kit has put into the pack already
        self.founded = False  # whether the Foundation has been asked for
        self.books: list[str] = []  # the manuals it owns, and the techniques it has learned out of them
        self.studied: list[str] = []
        self.opened: set[str] = set()  # the manuals it has learned something out of
        self.made = {"forged": 0, "immortal": 0, "joined": 0}  # arts of its own the character has already
        self.steps()

    @property
    def keeper(self):
        return path_access.gun_only(self.have["paths"])

    def steps(self) -> None:
        """The whole life of a new character. A level-up walks only the end of it (climb.py)."""
        self.path()
        self.being()
        self.origin()
        self.body()
        if not self.keeper:
            self.note(1, (row["id"] for row in self.menus.aspects), lambda key: self.why_aspect(key, known_is_fine=True))
        self.walk_paths(1)
        if self.keeper:
            gun.first(self)
        else:
            self.dao()
            self.library()
        for cl in range(1, self.level + 1):
            self.grow(cl)
        if not self.keeper:
            self.versions()
        self.craft()
        self.gear()

    # ------------------------------------------------------------------ one choice

    def slot(self, chapter: str, name: str, label: str, options: list[Option], *, needs: int = 1, why: Why = lambda _: None,
             optional: bool = False, shared: str | None = None, usual: bool = False, **extra: Any) -> list[str]:
        """Keep the legal picks of this choice, let the dice take what is open, and note what is missing."""
        known = {row["id"]: row for row in options}
        picked: list[str] = []
        for record_id in self.wanted.get(name, []):
            reason = "Not one of the choices here any more." if record_id not in known else why(record_id)
            if reason is None and len(picked) < needs and record_id not in picked:
                picked.append(record_id)
            elif reason is not None:
                self.dropped.append({"slot": name, "label": label, "id": record_id, "name": known.get(record_id, {}).get("name") or self.menus.names.get(record_id) or label, "why": reason})
        # An optional choice left empty on purpose stays empty.
        if self.rolls(chapter, optional) and len(picked) < needs and not (optional and name in self.wanted):
            picked += self.dice.pick(self, name, [row for row in options if row["id"] not in picked and why(row["id"]) is None], needs - len(picked), optional)
        if usual and not self.dice and not picked:
            picked = [options[0]["id"]]
        return self.show(chapter, name, label, picked, options, needs, why, optional, shared, **extra)

    def rolls(self, chapter: str, optional: bool = False) -> bool:
        return bool(self.dice) and chapter in self.fills and not (optional and chapter in self.finished)

    def show(self, chapter: str, name: str, label: str, picked: list[str], options: list[Option], needs: int, why: Why, optional: bool, shared: str | None, **extra: Any) -> list[str]:
        if picked or optional and name in self.wanted:
            self.choices[name] = picked
        if len(picked) < needs and not optional:
            self.missing.append(name)
        if self.quiet:
            return picked
        row = {"slot": name, "label": label, "needs": needs, "picked": picked, **extra}
        if optional:
            row["optional"] = True
        if shared:
            row["list"] = shared
        else:
            row["options"] = [{**option, "legal": False, "why_not": reason} if (reason := why(option["id"])) else option for option in options]
        self.chapters[chapter].append(row)
        return picked

    def rise(self, chapter: str, name: str, label: str, abilities: list[str], scores: dict[str, int], more: list[Option] = (), why: Why = lambda _: None, **extra: Any) -> list[str]:
        """+2 to one ability or +1 to two; ``more`` holds what may be taken instead."""
        options = [row for row in SCORE_RISES if row["id"][:3] in abilities]

        def reason(record_id: str) -> str | None:
            if ":" not in record_id:
                return why(record_id)
            return self.above_cap(scores, record_id)

        first = (self.wanted.get(name) or [""])[0]
        shown = [*options, *more]
        if self.rolls(chapter) and not first:
            first = self.dice.rise(self, scores, [row["id"] for row in shown if reason(row["id"]) is None])
            shown = [row for row in shown if row["id"].partition(":")[2] == first.partition(":")[2]]
        needs = 2 if first.endswith(":1") else 1
        return self.slot(chapter, name, label, shown, needs=needs, why=reason, **extra)

    def above_cap(self, scores: dict[str, int], rise: str) -> str | None:
        key, plus = rise.split(":")
        cap = ability_cap(self.have["cl"])
        return f"No score rises above {cap} in this Realm." if scores.get(key, 0) + int(plus) > cap else None

    # ------------------------------------------------------------------ the steps

    def path(self) -> None:
        wanted = self.wanted.get("path", [])
        available = [row for row in self.menus.paths if row["id"] != gun.PATH or len(wanted) <= 1]
        paths = self.slot("path", "path", "Path", available, needs=max(1, len(wanted)), most=len(self.menus.paths))
        paths.sort(key=[row["id"] for row in self.menus.paths].index)
        self.have["paths"] = paths
        for path_id in paths:
            keys = [{"id": key, "name": path_keys.ABILITY_NAMES[key]} for key in path_keys.key_options(path_id)]
            self.one_or_ask("path", f"key:{path_id}", f"Key ability for {path_keys.path_name(path_id)}", keys, usual=True)
        taught = {row["id"]: row["paths"] for row in self.menus.methods}

        def why(method_id: str) -> str | None:
            if not paths or set(taught[method_id]) == set(paths):
                return None
            return f"Teaches {' and '.join(path_keys.path_name(path_id) for path_id in taught[method_id])}."

        self.slot("path", "method", "Cultivation Method", self.menus.methods, why=why)

    def one_or_ask(self, chapter: str, name: str, label: str, options: list[Option], **more: Any) -> list[str]:
        """A choice with one possible answer is made without asking."""
        if len(options) == 1:
            self.choices[name] = [options[0]["id"]]
            return self.choices[name]
        return self.slot(chapter, name, label, options, **more)

    def being(self) -> None:
        people = self.slot("origin", "people", "People", self.menus.peoples, usual=True, line="How you came into the world. It changes no number: your Background says what you did there.")
        if people == [peoples.HALF_SPIRIT]:
            self.slot("origin", "likeness", "Whose likeness you carry", self.menus.likenesses, line="A spirit among your ancestors shows in you. You notice one narrow thing without trying, and crave another.")
        if people == [peoples.YAO]:
            self.slot("origin", "core", "A Demonic Core from birth", self.menus.birth_cores, optional=True, line="Some yao are born with one. It gives you three powers that all demons share, and the one you choose here.")
        self.slot("origin", "hunger", "A devil's hunger", self.menus.hungers, optional=True, line="A devil lives on something that belongs to other people. It changes no number, only how they look at you.")

    def origin(self) -> None:
        picked = self.slot("origin", "background", "Background", self.menus.backgrounds, shared="backgrounds")
        if picked and not self.keeper:
            routes = self.menus.routes(picked[0])
            options = [{"id": row["background_talent_choice_id"], "aspect": row["canonical_aspect_id"], "name": self.menus.talents[row["canonical_talent_id"]]["option"]["name"],
                        "line": self.menus.talents[row["canonical_talent_id"]]["option"]["line"], "group": row["background_aspect_name"]} for row in routes]
            talent = self.one_or_ask("origin", "background_talent", "Talent from the Background", options)
            if talent:
                route = next(row for row in routes if row["background_talent_choice_id"] == talent[0])
                self.choices["background_aspect"] = [route["background_aspect_choice_id"]]
                self.brought = [route["canonical_aspect_id"], route["canonical_talent_id"]]
                self.have["aspects"].add(self.brought[0])
                self.have["talents"].update(table_advance.base_ability_index().get(self.brought[0], []), self.brought[1:])
        if picked:
            abilities = self.menus.background_abilities(picked[0])
            self.rise("origin", "background_ability", "Ability scores the Background raises", abilities, {})
        origin = self.slot("origin", "origin", "Origin Insight", self.menus.origins, shared="origins")
        if origin:
            options = [{"id": name, "name": name[:1].upper() + name[1:]} for name in self.menus.origin_skills(origin[0])]
            ways = self.ways_train(options, 1)
            self.one_or_ask("origin", "origin_skill", "Trained by the Origin Insight", options, why=lambda name: f"Already trained by {ways[name]}." if name in ways else None)
        if not self.keeper:
            self.menus.spiritual_body(self)

    def ways_train(self, options: list[Option], needs: int) -> dict[str, str]:
        """What a Way of the draft trains is not rolled as well, where enough is left."""
        trains = {choice for slot, picks in self.wanted.items() if slot.startswith("pick:") for choice in picks}
        ways = {row["id"]: "a Way" for row in options if row["id"].lower().replace(" ", "_") in trains}
        return ways if self.dice and len(options) - len(ways) >= needs else {}

    def body(self) -> None:
        scores = numbers(self.wanted.get("scores", []))
        # Until the player spends the points, the usual spread for the Path stands.
        usual = not self.dice and not scores and bool(self.have["paths"])
        if usual or self.rolls("body"):
            scores = (self.dice or Dice()).scores(self)
        spent = sum(POINTS[value] for value in scores.values())
        full = len(scores) == len(ABILITIES) and spent == BUDGET
        self.choices.update({"scores": [f"{name}:{scores[name]}" for name in ABILITIES if name in scores]} if scores else {})
        if not full:
            self.missing.append("scores")
        self.chapters["body"].append({"slot": "scores", "label": "Ability scores", "needs": 6, **({"suggested": True} if usual else {}), "picked": self.choices.get("scores", []),
                                      "points": {"left": BUDGET - spent, "of": BUDGET, "costs": POINTS}, "options": [{"id": name, "name": path_keys.ABILITY_NAMES[name]} for name in ABILITIES]})
        rise = numbers(self.choices.get("background_ability", []))
        self.scores = {name: scores.get(name, 8) + rise.get(name, 0) for name in ABILITIES}
        held = {name: "the Background" for name in self.menus.background_skills(self.choices["background"][0])} if "background" in self.choices else {}
        held.update({name: "the Origin Insight" for name in self.choices.get("origin_skill", []) if name not in held})
        for path_id in self.have["paths"]:
            options = [{"id": name, "name": name} for name in self.menus.path_skills(path_id)]
            held.update(self.ways_train([row for row in options if row["id"] not in held], 2))
            picked = self.slot("body", f"skills:{path_id}", f"Skills from {path_keys.path_name(path_id)}", options, needs=2,
                               why=lambda name: f"Already trained by {held[name]}." if name in held else None)
            held.update({name: path_keys.path_name(path_id) for name in picked})

    def dao(self) -> None:
        for record_id in self.brought:  # what the Background taught asks its questions once the Path has trained the character
            self.learned(record_id, 1)
        body = {"line": INWARD} if self.have["paths"] == [path_access.BODY] else {}
        aspect = self.slot("dao", "aspect", "First Aspect", self.menus.aspects, why=lambda key: self.why_aspect(key, known_is_fine=True), shared="aspects", **body)
        if aspect:
            self.learn_aspect(aspect[0])
            self.talent_slot("arts", "aspect_talent", f"First talent of {self.menus.names[aspect[0]]}", 1, aspect[0])

    def grow(self, cl: int) -> None:
        self.have.update(cl=cl, pb=proficiency_bonus(cl))
        if cl > 1:
            self.walk_paths(cl)
        if cl >= 5 and self.have["paths"]:
            self.foundation(cl)
        if cl in RISE_LEVELS:
            self.advance(cl)
        if self.keeper:
            self.keep()
            return
        self.train(cl)
        self.note(cl, (row["id"] for row in self.menus.aspects), self.why_aspect)
        self.note(cl, self.near(), self.why_talent)
        self.talent_slot("arts", f"talent:{cl}", f"Talent of level {cl}", cl)

    def keep(self) -> None:
        """A level of Gun brings Gun, and from 21 on something for the Inner Land."""
        level = self.stood[gun.PATH]
        gun.teach(self, level)
        if level >= 21:
            gun.land_choices(self, level)

    def walk_paths(self, cl: int, climbs: bool = True) -> None:
        """What each Path brings on the levels it passes now."""
        for path_id, passed in risen(self.stood, self.have["paths"], cl, climbs, self.choices).items():
            levels = path_keys.PATHS[path_id]["subpath_levels"]
            if levels and levels[0] in passed:
                self.subpath(path_id, cl)
            schools = [key for key in self.subpaths if source().subpaths[key]["owning_path_id"] == path_id]
            for level in passed:
                self.stood[path_id] = level
                for row in level_features(self.rules, [path_id], schools, level):
                    self.features.append(row["canonical_id"])
                    self.pick_feature("path", row, cl)

    def subpath(self, path_id: str, cl: int) -> None:
        picked = self.slot("path", f"subpath:{path_id}", f"Subpath of {path_keys.path_name(path_id)}", self.menus.subpaths(path_id), level=cl)
        self.subpaths += picked
        scar = acquisition_choices.definitions()["void_scar"]
        if scar["parent_id"] in picked:
            marks = scar["prompt"].split("Examples include ")[1].split(". ")[0].replace(" or ", " ").split(", ")
            self.slot("path", "scar", "The Void Scar", [{"id": mark, "name": mark[:1].upper() + mark[1:]} for mark in marks], level=cl)

    def pick_feature(self, chapter: str, feature: dict[str, str], cl: int) -> None:
        """A lasting choice printed in something the character has."""
        for row in feature_choices.menu([feature], self.built):
            if row.get("acquisition"):
                continue
            key = row["feature_id"]
            if row.get("wheel") == "foundation":
                self.foundation(cl)
                if self.choices.get("foundation"):
                    seats = verified_foundation_records()[self.choices["foundation"][0]].get("seated_wheels")
                    if seats:
                        row["options"] = [o for o in row["options"] if o["id"] in seats]
            options = [{"id": option["id"], "name": option.get("name") or option["id"]} for option in row["options"]]
            picked = self.slot(chapter, f"pick:{key}", feature["display_name"], options, level=cl, line=row["prompt"], told=row["pool"].split("#")[0])
            if picked:
                self.built[key] = {"choice": picked[0]}

    def foundation(self, cl: int) -> None:
        paths = self.have["paths"]
        if not self.founded:
            self.founded = True
            records = verified_foundation_records()
            verdicts = {key: table_foundation.status(record, paths) for key, record in records.items()}
            opened = feature_choices.wheels(self.built, cl)["open"]
            for key, record in records.items():
                seats = record.get("seated_wheels")
                if seats and not set(seats).intersection(opened):
                    verdicts[key] = {"legal": False, "reasons": ["Open the " + " or ".join(seats) + " Wheel first."]}
            self.slot("path", "foundation", "Foundation", self.menus.foundations(), level=cl, why=lambda key: None if verdicts[key]["legal"] else sentence(verdicts[key]["reasons"]))

    def advance(self, cl: int) -> None:
        stands = self.standing()
        verdicts: dict[str, str | None] = {}

        def why(record_id: str) -> str | None:
            if record_id not in verdicts:
                verdicts[record_id] = self.why_insight(record_id, stands) if record_id in self.menus.insights else self.why_inheritance(record_id)
            return verdicts[record_id]

        others = [*self.insights_at(cl, why), *(self.menus.inheritances if cl > 20 and not self.keeper else ())]
        self.note(cl, (row["id"] for row in others), why)
        picked = self.rise("arts", f"rise:{cl}", f"Rise of level {cl}", list(ABILITIES), self.scores, others, why, level=cl, shared="insights")
        if not picked:
            return
        if ":" in picked[0]:
            gains = numbers(picked)
        elif picked[0] in self.menus.talents:
            self.learn_talent(picked[0], cl)
            return
        else:
            self.insights.append(picked[0])
            rule = self.menus.insight_rise(picked[0])
            options = [{"id": f"{key}:{rule['amount']}", "name": f"{path_keys.ABILITY_NAMES[key]} +{rule['amount']}"} for key in rule["allowed_abilities"]] if rule else []
            gains = numbers(self.one_or_ask("arts", f"rise_ability:{cl}", f"Score raised by {self.menus.names[picked[0]]}", options, level=cl,
                                            why=lambda key: self.above_cap(self.scores, key))) if options else {}
            self.pick_feature("arts", {"canonical_id": picked[0], "display_name": self.menus.names[picked[0]]}, cl)
        for key, plus in gains.items():
            self.scores[key] += plus

    def insights_at(self, cl: int, why: Why) -> list[Option]:
        """Those that may be taken at this level."""
        return [row["option"] for row in self.menus.insights.values()]

    def library(self) -> None:
        """The martial manuals it owns."""
        if self.have["paths"]:
            self.books = self.slot("arts", "manuals", "Martial manuals", self.menus.manuals, needs=6 * manuals.dice(self.level), why=self.why_manual, optional=True, shared="manuals")

    def why_manual(self, book_id: str) -> str | None:
        book = manuals.books()[book_id]
        return f"Written for level {book['cl']}." if book["cl"] > self.level else next(filter(None, (self.why_aspect(way, known_is_fine=True) for way in manuals.ways(book))), None)

    def study(self, cl: int) -> int:
        """The techniques it learns out of its manuals at this level, and how many of them take the place of an extra art."""
        waiting = [row for row in self.menus.techniques if row["book"] in self.books and row["cl"] <= cl and row["id"] not in self.studied]
        places = TRAINING_LIMIT - len(self.wanted.get(f"training:{cl}", []))
        book_of = {row["id"]: row["book"] for row in waiting}
        price = lambda chosen: manuals.price(self.opened, [book_of[key] for key in chosen])

        def legal(chosen: list[str]) -> list[str]:
            return [row["id"] for row in waiting if row["id"] not in chosen and price([*chosen, row["id"]]) <= places]

        def rolled(chosen: list[str]) -> list[str]:
            """All that cost nothing, and now and then one more."""
            free = [key for key in legal(chosen) if price([*chosen, key]) == 0]
            return free or (legal(chosen) if price(chosen) == 0 and self.dice.random.random() < 0.5 else [])

        firsts = {*book_of.values()}
        needs = min(len(waiting), places + len(firsts) - manuals.price(self.opened, [*firsts]))
        if not needs:
            return 0
        name = f"study:{cl}"
        picked = self.stack("arts", name, f"Techniques from your manuals at level {cl}", waiting, needs, legal, lambda key, chosen: "No place for an extra art is left at this level.", rolled, "techniques", level=cl)
        if self.rolls("arts", optional=True):
            self.choices[name] = picked  # a level at which the dice learned none stays without one
        paid = price(picked)
        self.studied += picked
        self.opened |= {book_of[key] for key in picked}
        return paid

    def train(self, cl: int) -> None:
        """Extra arts: a new Aspect with one of its talents, another talent, an art out of the journal without its Aspect, or a technique out of a manual."""
        places = TRAINING_LIMIT - self.study(cl)
        name, label = f"training:{cl}", f"Extra arts of level {cl}"
        wanted = sorted(self.wanted.get(name, []), key=lambda key: key in self.menus.talents)
        picked: list[str] = []
        for record_id in wanted[:places]:
            reason = None if self.recorded(record_id) else self.why_talent(record_id) if record_id in self.menus.talents else self.why_aspect(record_id)
            if reason:
                self.dropped.append({"slot": name, "label": label, "id": record_id, "name": self.menus.names.get(record_id, ""), "why": reason})
            else:
                picked.append(record_id)
                self.train_one(cl, record_id)
        while self.rolls("arts", optional=True) and name not in self.wanted and len(picked) < min(places, self.dice.extra(self, cl)):
            record_id = self.dice.train(self, cl)
            if record_id is None:
                break
            picked.append(record_id)
            self.train_one(cl, record_id)
        self.show("arts", name, label, picked, [], places, lambda _: None, True, "talents", more="aspects", level=cl)

    def recorded(self, record_id: str) -> bool:
        """Whether it can be learned as a Recorded Art now: exactly as it is written, without its Aspect."""
        return False

    def train_one(self, cl: int, record_id: str) -> None:
        if self.recorded(record_id):
            self.choices.setdefault("recorded", []).append(record_id)
        if record_id in self.menus.talents:
            self.learn_talent(record_id, cl)
        else:
            self.learn_aspect(record_id)
            self.talent_slot("arts", f"bonus:{record_id}", f"First talent of {self.menus.names[record_id]}", cl, record_id)

    def talent_slot(self, chapter: str, name: str, label: str, cl: int, aspect_id: str | None = None, **more: Any) -> None:
        options = [self.menus.talents[key]["option"] for key in self.near(aspect_id)] if self.quiet else self.menus.talent_options
        extra = {"group": self.menus.names[aspect_id]} if aspect_id else more
        firsts = aspect_id and feature_choices.first_talents(aspect_id, self.forms.get(aspect_id, ()), [key for key in self.near(aspect_id) if self.why_talent(key) is None])

        def why(key: str) -> str | None:
            if aspect_id and self.menus.talents[key]["aspect"] != aspect_id:
                return f"Not a talent of {self.menus.names[aspect_id]}."
            return self.why_talent(key) or (f"{self.menus.names[aspect_id]} does not begin with it. You can learn it later." if aspect_id and key not in firsts else None)

        for record_id in self.slot(chapter, name, label, options, why=why, shared="talents", level=cl, **extra):
            self.learn_talent(record_id, cl)

    def stack(self, chapter: str, name: str, label: str, options: list[Option], needs: int, legal: Callable[[list[str]], list[str]],
              why: Callable[[str, list[str]], str | None] = lambda key, chosen: "No room or budget left for it.", rolled: Callable[[list[str]], list[str]] | None = None, shared: str | None = None, **extra: Any) -> list[str]:
        """Several picks, each limited by the ones before it: enchantments of one weapon, purchases from one purse. ``rolled``: what the dice would take next."""
        names = {row["id"]: row["name"] for row in options}
        weigh = getattr(self.dice, f"_{name.partition(':')[0]}", self.dice.graded) if self.dice else None
        picked: list[str] = []
        for record_id in self.wanted.get(name, []):
            if record_id in legal(picked):
                picked.append(record_id)
            else:
                self.dropped.append({"slot": name, "label": label, "id": record_id, "name": names.get(record_id, ""),
                                     "why": why(record_id, picked) if record_id in names else "Not one of the choices here any more."})
        while self.rolls(chapter, optional=True) and name not in self.wanted and len(picked) < needs and (left := set((rolled or legal)(picked))):
            picked.append(self.dice.one([row for row in options if row["id"] in left], lambda row: weigh(self, name, row))["id"])
        still_open = cache(lambda: {*legal(picked), *picked})
        return self.show(chapter, name, label, picked, options, needs, lambda key: None if key in still_open() else why(key, picked), True, shared, **extra)

    def versions(self, began: int = 0) -> None:
        """A version for each Aspect that has none yet, once its other arts are known, and the talents that versions bring.
        ``began``: the level up to which those held before have brought theirs."""
        name, label, known, picked = "versions", "Versions of your Aspects", self.have["talents"], []
        before = aspect_versions.held(known)
        options = [row for key in sorted(self.have["aspects"] - {row["aspect_id"] for row in before.values()}) for row in self.versions_of(key)]
        aspect_of = {row["id"]: row["group"] for row in options}
        if wanted := self.wanted.get(name):
            last = {aspect_of.get(key, key): key for key in wanted}.values()  # of two for one Aspect
            self.dropped += [{"slot": name, "label": label, "id": key, "name": self.menus.names[key], "why": "Each Aspect has one version at most."} for key in wanted if key not in last]
            self.wanted = {**self.wanted, name: [*last]}
        if needs := len({*aspect_of.values()}):
            picked = self.slot("arts", name, label, options, needs=needs, optional=True, level=self.level, line=VERSIONS, why=lambda key: aspect_versions.refused(key, known))
        known.update(picked)
        for key, row in sorted({**before, **aspect_versions.held(picked)}.items()):
            for number, gift in enumerate(row["version"].get("gives", ())):
                if (began if key in before else 0) < gift["from_cl"] <= self.level:
                    self.gift(f"gift:{key}:{number}", row, gift["of"])

    def versions_of(self, aspect_id: str) -> list[Option]:
        return self.menus.versions.get(aspect_id, [])

    def gift(self, name: str, version: dict[str, Any], of: list[str]) -> None:
        """A talent for nothing: the printed one, one of several, or, when none of those is left, any other of the Aspect."""
        left = [key for key in of if key not in self.have["talents"] and (len(of) == 1 or self.why_talent(key) is None)]
        left = left or [key for key in self.near(version["aspect_id"]) if self.why_talent(key) is None]
        if left:
            for record_id in self.one_or_ask("arts", name, f"Talent from {version['name']}", [self.menus.talents[key]["option"] for key in left], level=self.level):
                self.learn_talent(record_id, self.level)

    def craft(self) -> None:
        """What the finished character makes of its arts: Forged Techniques from level 5, one Immortal Art with each level from 15 on."""
        if self.keeper:
            if places := gun.capacity(self.stood[gun.PATH]):
                self.makes("joined", "Joined Moves", places, optional=True)
            return
        if self.level >= 5:
            self.makes("forged", "Forged Techniques", self.have["pb"], optional=True)
        if self.level >= 15 and self.have["paths"]:
            self.makes("immortal", "Immortal Arts", self.level - 14)

    def makes(self, kind: str, label: str, needs: int, **more: Any) -> None:
        """The place in the Arts chapter for the arts of a kind that the character makes itself; settle() fills it."""
        self.chapters["arts"].append({"slot": kind, "label": label, "needs": needs, "picked": [], "designs": [], "level": self.level, **more})

    def settle(self, kind: str, works: Any) -> None:
        """Keep the designs this character can still have, and say why the others go."""
        row, kept = next((row for row in self.chapters["arts"] if row["slot"] == kind), {"label": "What it made itself", "designs": []}), []
        for design in self.draft["designs"][kind]:
            why = works.why_not(design) if len(kept) < works.places - self.made[kind] else ["There is no place left for it."]
            if why:
                self.dropped.append({"slot": kind, "label": row["label"], "id": design["name"], "name": design["name"], "why": " ".join(why)})
            else:
                kept.append(design)
                row["designs"].append(works.shown(design))
        self.draft = {**self.draft, "designs": {**self.draft["designs"], kind: kept}}

    def gear(self) -> None:
        if not self.choices.get("background") or not self.have["paths"]:
            return
        path_id = highest_path(self.have["paths"], {str(self.level): self.have["paths"][0]})
        option = self.slot("gear", "kit", f"Gear of {path_keys.path_name(path_id)}", self.menus.kits(path_id))
        if not option:
            return
        labels: list[str] = []
        for menu in choice_menus(self.choices["background"][0], path_id, option[0]):
            rows = {menu["options"][index]: {"id": str(index), "name": menu["options"][index], "line": weapon_line(menu["items"][index])} for index in reversed(menu["allowed_indices"])}
            labels.append(menu["printed"] or kit_label(menu, labels))
            name, options = f"kit:{menu['choice_id']}", list(reversed(rows.values()))
            picked = self.one_or_ask("gear", name, labels[-1], options)
            if not picked:
                self.assumed[name] = [options[0]["id"]]
            self.armed |= {option["name"] for option in options if option["id"] in picked}
        bought = self.shop(path_id, self.choices["background"][0]) if option[0] == "option_b" else []
        if self.level > 1 and not self.quiet:
            self.chapters["gear"][0]["line"] = f"What you owned at level 1. The money of level {self.level} is spent further down, on treasures."
        if self.level > 1:
            self.treasures(path_id, self.choices["background"][0])
        # The best weapon is in hand unless the player says which one, or that the hands stay free.
        owned = [key for key, ways in kit_places(self.choices["background"][0], path_id, option[0]).items()
                 if any(number is None or self.choices.get(f"kit:{menu}") == [str(number)] for menu, number in ways)]
        owned += [key for key in bought if key not in owned and item_definition(key)["category"] == "weapon"]
        self.slot("gear", "wielded", "In hand when a fight begins", [
            *([{"id": "treasure_weapon", "name": "The treasure weapon"}] if self.choices.get("treasure_weapon") else []),
            *({"id": key, "name": item_definition(key)["name"]} for key in owned), {"id": "unarmed", "name": "Bare hands"}], optional=True)

    def shop(self, path_id: str, background_id: str) -> list[str]:
        """What the silver of a kit without ready gear buys."""
        goods = {row["id"]: row for row in self.menus.goods}
        picks = {name[4:]: int(chosen[0]) for name, chosen in {**self.assumed, **self.choices}.items() if name.startswith("kit:")}
        purse = deterministic_kit_coin_cc(background_id, path_id, "option_b", picks=picks)

        def left(chosen: list[str]) -> int:
            return purse - sum(goods[key]["price"] for key in chosen if key in goods)

        def paid(chosen: list[str]) -> list[str]:
            return [key for key, row in goods.items() if key not in chosen and row["price"] <= left(chosen)]

        bought = self.stack("gear", "bought", "Bought with silver", self.menus.goods, 12, paid, rolled=lambda chosen: paid(chosen) if len(chosen) < 3 else [])
        if not self.quiet:
            self.chapters["gear"][-1]["line"] = f"{left(bought) / 10:g} of {purse / 10:g} silver taels left."
        return bought

    def treasures(self, path_id: str, background_id: str) -> None:
        """What the starting budget of a higher level buys: a weapon, armour, wonders and supplies. The rest stays money."""
        def split(**taken: Any) -> dict[str, Any]:
            return treasure_catalog.treasure_plan(self.level, background_id, path_id, **taken)

        plan, begun = split(), len(self.chapters["gear"])
        budget = gold(plan["budget_gt"])

        def handled(aspects: Iterable[str]) -> set[str]:
            return {row["item_id"] for row in treasure_weapons.aspect_fit_chassis(aspects, path_id, self.scores)
                    if not treasure_weapons.heavy_unfit(row, self.scores) and Dice.hand(self, row["properties"] or "") >= 12}

        # Whoever is too weak for the weapons of their Aspects carries one that their Path trains.
        fits = handled(self.have["aspects"]) or handled(())
        grade = self.treasure_grade("weapon", treasure_weapons.authority(), plan, plan["budget_gt"])
        plan = split(weapon_grade=grade)
        weapons = [{"id": row["item_id"], "name": row["name"], "line": weapon_line(row), "group": "Suits the character" if row["item_id"] in fits else "Other weapons"}
                   for row in treasure_weapons.chassis_options()]
        bare = " That leaves too little for treasure armour." if plan["armor_grade"] and plan["budget_gt"] - plan["weapon_gt"] < plan["armor_gt"] else ""
        weapon = self.slot("gear", "treasure_weapon", "Treasure weapon", weapons, optional=True, level=self.level,
                           line=f"Of {grade} grade, it takes {plan['weapon_gt']:,.10g} of your {budget}.{bare} Go without it and you keep the money.")
        if not self.quiet:
            top = self.chapters["gear"][begun]
            top["line"] = (f"You begin level {self.level} with {budget}: {plan['baseline_gt']:,} for the level, times {plan['budget_gt'] / plan['baseline_gt']:g} "
                           f"for your {plan['wealth_tier']} background. {top['line']}")
        if weapon:
            material = self.slot("gear", "treasure_weapon_material", "Material of the weapon", treasure_rows(treasure_weapons.material_options(grade), "material_id", "property_text"), level=self.level)
            if material:
                self.stack("gear", "treasure_weapon_enchantments", "Enchantments of the weapon", treasure_rows(treasure_weapons.authority()["enchantments"], "enchantment_id"), 6,
                           lambda chosen: [row["enchantment_id"] for row in treasure_weapons.enchantment_options(weapon[0], material[0], grade, chosen)], level=self.level)
        taken = {"weapon_taken": bool(weapon), "weapon_grade": grade}
        armour, finest = [], None
        left = split(**taken, armor_taken=False)["purse_gt"]
        if plan["armor_grade"] and plan["armor_gt"] <= left:
            finest = self.treasure_grade("armor", treasure_armor.authority(), plan, left)
            plan = split(**taken, armor_grade=finest)
            armours = [{"id": row["item_id"], "name": row["name"], "line": f"Armor Class {row['armor_class']}."} for row in treasure_armor.chassis_options(path_id)]
            armour = self.slot("gear", "treasure_armor", "Treasure armour", armours, optional=True, level=self.level,
                               line=f"Of {finest} grade, it takes {plan['armor_gt']:,.10g} of the {gold(left)} left. Go without it and you keep the money.")
            if armour:
                stuff = self.slot("gear", "treasure_armor_material", "Material of the armour", treasure_rows(treasure_armor.material_options(finest, armour[0]), "material_id", "property_text"), level=self.level)
                if stuff:
                    self.stack("gear", "treasure_armor_enhancements", "Enhancements of the armour", treasure_rows(treasure_armor.authority()["enhancements"], "enhancement_id"), 6,
                               lambda chosen: [row["enhancement_id"] for row in treasure_armor.enhancement_options(armour[0], stuff[0], finest, chosen)], level=self.level)
        plan = split(**taken, armor_taken=bool(armour), armor_grade=finest)
        slots = 5 if "tianxia.subpath.qi.artifact_cultivator.feature.treasure_resonance" in self.features else treasure_catalog.ATTUNEMENT_SLOTS
        kept = [key for key in self.wanted.get("consumables", []) if key in {row["consumable_id"] for row in treasure_catalog.consumable_options(plan, [])}]
        shelf = self.menus.lists["wondrous"]
        wonders = self.stack("gear", "wondrous", "Wondrous treasures", shelf, len(shelf), lambda chosen: [row["treasure_id"] for row in treasure_catalog.wondrous_options(plan, chosen, kept)],
                             lambda key, chosen: treasure_catalog.why_not(plan, "wondrous", key, treasure_catalog.left_gt(plan, chosen, kept)),
                             rolled=lambda chosen: self.dice.wonders(self, plan, chosen, kept, slots - bool(weapon) - bool(armour)), shared="wondrous", level=self.level)
        shelf = self.menus.lists["consumables"]
        supplies = self.stack("gear", "consumables", "Pills, talismans and other supplies", shelf, len(shelf), lambda chosen: [row["consumable_id"] for row in treasure_catalog.consumable_options(plan, chosen, wonders)],
                              lambda key, chosen: treasure_catalog.why_not(plan, "consumables", key, treasure_catalog.left_gt(plan, wonders, chosen)),
                              rolled=lambda chosen: self.dice.supplies(plan, wonders, chosen), shared="consumables", level=self.level)
        if self.quiet:
            return
        left = treasure_catalog.left_gt(plan, wonders, supplies)
        for slot in self.chapters["gear"][-2:]:
            slot["line"] = f"{left:,.10g} of your {budget} left. What you don't spend stays with you as money."
            self.shelves[slot["slot"]] = {key: {"legal": False, "why_not": why} for key in treasure_catalog.goods(slot["slot"]) if (why := treasure_catalog.why_not(plan, slot["slot"], key, left))}
        self.chapters["gear"][-2]["line"] += f" You can attune to {'five' if slots == 5 else 'four'} at once, weapon and armour included, and choose them anew before each fight."

    def treasure_grade(self, what: str, rules: dict[str, Any], plan: dict[str, Any], left: float) -> str:
        """The grade of the treasure weapon or armour: what the player chose. Until they do, the usual one stands."""
        usual, kinds = plan[f"{what}_grade"], {grade: rules["grades"][grade] for grade in treasure_weapons.grades_up_to(rules, plan["realm_cap"])}
        if len(kinds) == 1:
            return usual
        prices = {grade: row["appraisal_gt"] * plan["rate"] for grade, row in kinds.items()}
        options = [{"id": grade, "name": grade, "line": f"{gold(prices[grade])}. +{row['refinement_bonus']}, with room for enchantments worth +{row['enchantment_capacity']}."} for grade, row in kinds.items()]
        picked = self.slot("gear", f"treasure_{what}_grade", f"Grade of the treasure {'weapon' if what == 'weapon' else 'armour'}", options, optional=True, level=self.level,
                           why=lambda grade: treasure_catalog.too_dear(prices[grade], left), line="A lower grade leaves you more money for everything else.")
        if not picked and not self.quiet:
            self.chapters["gear"][-1].update(picked=[usual], suggested=True)
        return (picked or [usual])[0]

    # ------------------------------------------------------------------ what may be learned

    def note(self, cl: int, record_ids: Iterable[str], why: Why) -> None:
        if not self.quiet:
            self.opens.update({key: cl for key in record_ids if key not in self.opens and why(key) is None})

    def near(self, aspect_id: str | None = None) -> list[str]:
        """The talents of the Aspects the character knows."""
        return [key for known in ([aspect_id] if aspect_id else sorted(self.have["aspects"])) for key in self.menus.talents_of.get(known, [])]

    def seldom(self, record_id: str) -> bool:
        """Whether something hard to come by stays closed. The dice take it only where the player has; a player may take anything."""
        return bool(self.dice) and not any(record_id in picks for picks in self.wanted.values())

    def why_aspect(self, aspect_id: str, known_is_fine: bool = False) -> str | None:
        have = {**self.have, "aspects": set()} if known_is_fine else self.have
        status = table_advance.aspect_status(aspect_id, have if self.seldom(aspect_id) and not known_is_fine else {**have, "taught": (aspect_id,)})
        return None if status["legal"] else sentence(status["reasons"])

    def why_inheritance(self, record_id: str) -> str | None:
        """A rise of the Mythic Realms may bring a Secret Inheritance."""
        return self.why_talent(record_id, won=True) if self.have["cl"] > 20 else "Taken as a talent, or with a rise from level 22 on."

    def why_talent(self, record_id: str, won: bool = False) -> str | None:
        row, won = self.menus.talents[record_id], won or not self.seldom(record_id)
        if record_id in self.have["talents"]:
            return "Already known."
        if not row["open"] and not won:
            return "A secret inheritance, won in play or taken with a rise from level 22 on."
        if row["aspect"] not in self.have["aspects"]:
            return f"Needs {row['option']['group']}."
        if row["minimum"] > self.have["cl"]:
            return f"Needs level {row['minimum']}."
        record, contract = row["record"], feature_choices.contracts().get(record_id) or {}
        if contract.get("acquisition") and all(closed := [form["why"] for form in self.open_forms(contract).values()]):
            return closed[0] if closed else "You have learned all of it."
        if wheels := record.get("required_wheels"):
            opened = feature_choices.wheels(self.built, self.have["cl"])["open"]
            if len(wheels.intersection(opened)) < record["wheel_count"]:
                return f"Needs {record['raw_prerequisite_text']}."
        status = table_advance.talent_status(record, self.have, won=won)
        if not status["legal"]:
            return sentence(status["reasons"])
        refused = path_access.blocked(record_id, self.have["paths"], owned_ids=self.have["talents"], learned=self.have["aspects"])
        return sentence([refused]) if refused else None

    def why_insight(self, record_id: str, stands: dict[str, Any]) -> str | None:
        record = self.menus.insights[record_id]["record"]
        if (record.get("minimum_cl") or 1) > self.have["cl"]:
            return f"Needs level {record['minimum_cl']}."
        status = table_growth.insight_status(record, stands)
        return (status["story"] or None) if status["legal"] else sentence(status["reasons"])

    def standing(self) -> dict[str, Any]:
        """What the character brings to the list of Insights at this point of the walk."""
        names = [{"name": resource_name(resource["resource_id"])} for path_id in self.have["paths"]
                 for resource in published_path_records()[path_id]["compatibility"]["factory"]["stage2_authority"]["resources"]]
        return table_growth.standing({
            "background_and_origin": self.sheet.get("background_and_origin") if hasattr(self, "sheet") else {
                f"{key}_record_id": self.choices[key][0] for key in ("background", "origin") if self.choices.get(key)},
            "identity": {"cultivation_level": self.have["cl"], "path_ids": self.have["paths"], "proficiency_bonus": self.have["pb"]},
            "aspects_and_talents": {"aspect_record_ids": sorted(self.have["aspects"]), "learned_talent_record_ids": sorted(self.have["talents"]),
                                    "cultivation_insight_record_ids": list(self.insights), "cultivation_insight_occurrences": [{"insight_id": key} for key in self.insights], **self.taught,
                                    "automatic_aspect_component_record_ids": [key for aspect_id in sorted(self.have["aspects"]) for key in table_advance.base_ability_index().get(aspect_id, []) if key in self.have["talents"]]},
            "path_and_subpath": {"subpath_record_ids": self.subpaths, "path_feature_record_ids": self.features, "feature_build_choices": self.built},
            "ability_scores_and_statistics": {"primary_resource": {"name": names[0]["name"] if names else "", "definitions": names},
                                              "abilities": [{"ability": key, "score": score} for key, score in self.scores.items()]},
        }, trained=self.trained())

    def trained(self) -> list[str]:
        """The skills and tools it has been trained in so far."""
        from .sheet import proficient
        return [*(table_growth.training(self.sheet) if hasattr(self, "sheet") else proficient(self.rules, self.choices)), *feature_choices.trainings(self.taught)]

    def learn_aspect(self, aspect_id: str) -> None:
        if aspect_id in self.have["aspects"]:
            return  # the life before can teach the Aspect they chose
        self.have["aspects"].add(aspect_id)
        self.have["talents"].update(table_advance.base_ability_index().get(aspect_id, []))
        self.learned(aspect_id, self.have["cl"])

    def settle_bases(self) -> None:
        """The base abilities of the known Aspects, of those to pick from only the picked ones."""
        every = [key for aspect_id in self.have["aspects"] for key in table_advance.base_ability_index().get(aspect_id, [])]
        picked = feature_choices.picked_components({"automatic_aspect_component_record_ids": every, "cultivation_insight_record_ids": self.insights, **self.taught})
        self.have["talents"] -= {*every} - {*picked}
        self.have["talents"] |= {*picked} - aspect_versions.given_up(self.have["talents"])

    def learn_talent(self, record_id: str, cl: int) -> None:
        self.have["talents"].add(record_id)
        self.learned(record_id, cl)

    def learned(self, record_id: str, cl: int) -> None:
        """Something just learned may ask for a lasting choice of its own."""
        for key, contract in feature_choices.contracts().items():
            asks = contract.get("acquisition")
            if asks and record_id in (asks.get("aspect_id"), asks.get("talent_id")):
                self.pick_learning(key, contract, cl)
            elif not asks and key.split("#")[0] == record_id and record_id in self.menus.talents:
                self.pick_feature("arts", {"canonical_id": key, "display_name": contract["name"]}, cl)

    def pick_learning(self, key: str, contract: dict[str, Any], cl: int) -> None:
        """Which of several forms was learned: a formation pattern, a saber method."""
        field = contract["acquisition"]["field"]
        if "gift" in contract:
            self.train_by_aspect(key, contract, cl)
            return
        known = self.taught.setdefault(field, [])
        rows, name, aspect_id = self.open_forms(contract), f"pick:{key}", contract["acquisition"].get("aspect_id")
        legal = [form for form, row in rows.items() if not row["why"]]
        began = [*self.wanted.get("aspect_talent", ()), *self.wanted.get(f"bonus:{aspect_id}", ())]
        if name not in self.wanted and (fits := [form for form in legal if set(began) & set(feature_choices.begins(form))]):
            self.wanted = {**self.wanted, name: fits}  # the first talent, chosen already, says which form it belongs to
        picked = self.slot("arts", name, contract["name"], [{"id": form, "name": row["name"], **self.menus.does(row["record"])} for form, row in rows.items()], why=lambda form: rows[form]["why"], level=cl)
        if aspect_id:
            self.forms[aspect_id] = picked or legal
        if not picked:
            chosen = {choice for name, picks in self.wanted.items() if name.startswith("pick:") for choice in picks}
            picked = self.assumed[name] = [next(form for form in legal if form not in chosen)]
        known += [value for option in contract["options"] if option["id"] in picked for value in option["grants"][field]]
        self.settle_bases()

    def train_by_aspect(self, key: str, contract: dict[str, Any], cl: int) -> None:
        """What a new Aspect trains the character in, or the talent it teaches somebody trained already."""
        name = f"pick:{key}"
        chosen = {choice for slot, picks in self.wanted.items() if slot != name for choice in picks} if self.dice else ()
        options = [{"id": option["id"], "name": option["name"], **(self.menus.does(option["id"]) if option["id"] in self.menus.talents else {})}
                   for option in feature_choices.open_gifts(contract, self.trained(), self.have["paths"], self.have["talents"])
                   if option["id"] not in self.menus.talents or option["id"] not in chosen and self.why_talent(option["id"]) is None]
        for picked in self.one_or_ask("arts", name, contract["name"], options, level=cl) if options else ():
            self.taught[key] = [picked]
            if picked in self.menus.talents:
                self.learn_talent(picked, cl)

    def open_forms(self, contract: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """The forms not learned yet, each with ``why`` it cannot be learned now."""
        field = contract["acquisition"]["field"]
        return {option["id"]: {"name": option["name"], "record": option.get("record", option["id"]), "why": feature_choices.unmet(option, self.have["paths"], self.have["aspects"])}
                for option in contract["options"] if not set(option["grants"][field]) & set(self.taught.get(field, ()))}

    # ------------------------------------------------------------------ the answer

    def lists(self) -> dict[str, dict[str, dict[str, Any]]]:
        """What this character may take of each shared list, by id: the level it opens at, or why it stays closed. A talent
        left out belongs to an Aspect the character does not know."""
        def state(record_id: str, why: Why) -> dict[str, Any]:
            if record_id in self.opens:
                return {"cl": self.opens[record_id]}
            after = self.after(record_id) if record_id in self.menus.talents else []
            waits = {"after": after, "cl": self.menus.talents[record_id]["minimum"]} if after else {}
            return {"legal": False, "why_not": why(record_id), **waits}

        lists = {
            "backgrounds": {}, "origins": {}, **self.shelves,
            "aspects": {row["id"]: state(row["id"], self.why_aspect) for row in self.menus.aspects},
            "talents": {key: state(key, self.why_talent) for key in self.near()},
            "manuals": {row["id"]: {"cl": 1} for row in self.menus.manuals if self.have["paths"] and self.why_manual(row["id"]) is None},
            "techniques": {row["id"]: {"cl": row["cl"]} for row in self.menus.techniques if row["book"] in self.books},
        }
        if self.have["paths"] and self.level >= RISE_LEVELS[0]:
            stands = self.standing()
            lists["insights"] = {**{key: state(key, lambda key: self.why_insight(key, stands)) for key in self.menus.insights},
                                 **{row["id"]: state(row["id"], self.why_inheritance) for row in self.menus.inheritances}}
        if self.keeper:
            for name in ("gun", "immortal_gun"):
                lists[name] = {row["id"]: {"legal": False, "why_not": f"Needs level {row['cl']}."} for row in self.menus.lists[name] if row["cl"] > self.level}
            lists["backgrounds"] = {row["id"]: {"line": row["line"].split("Teaches ")[0] + "Brings one Gun."} for row in self.menus.backgrounds}
            for key in ("aspects", "talents", "manuals", "techniques"):
                del lists[key]
        elif self.have["paths"]:
            self.suggest(lists)
        return lists

    def suggest(self, lists: dict[str, dict[str, dict[str, Any]]], count: int = 6) -> None:
        """Mark the handful of each list that the dice would weigh highest for this character."""
        dice = Dice()
        chosen = {key for picks in self.choices.values() for key in picks}
        for name, weigh in (("aspects", dice._aspect), ("talents", dice._talent), ("backgrounds", dice._background)):
            rows = [row for row in self.menus.lists[name] if row["id"] not in chosen | self.have["talents"] | self.have["aspects"] and
                    (name == "backgrounds" or lists[name].get(row["id"], {"legal": False}).get("legal", True))]
            weights = {row["id"]: weigh(self, name, row) for row in rows}
            for key in sorted(weights, key=weights.get, reverse=True)[:count]:
                if weights[key] > min(weights.values()):
                    lists[name].setdefault(key, {})["best"] = True

    def after(self, record_id: str) -> list[str]:
        """The talents still to learn first, when nothing else stands in the way."""
        row = self.menus.talents[record_id]
        if row["aspect"] not in self.have["aspects"]:
            return []
        wanted = [rule["target_id"] for rule in row["record"].get("typed_constraints") or []
                  if rule.get("kind") == "talent" and rule.get("target_id") in self.menus.talents and rule["target_id"] not in self.have["talents"]]
        ready = {**self.have, "cl": TOP, "talents": self.have["talents"] | set(wanted)}
        return wanted if wanted and table_advance.talent_status(row["record"], ready, won=True)["legal"] and not path_access.blocked(record_id, self.have["paths"], learned=self.have["aspects"]) else []

    def look(self) -> dict[str, Any]:
        self.missing += [row["slot"] for row in self.chapters["arts"] if "designs" in row and not row.get("optional") and len(row["designs"]) < row["needs"]]
        missing = set(self.missing)
        done = {key: all(row["slot"] not in missing for row in rows) and (bool(rows) or key in ("idea", "person")) for key, rows in self.chapters.items()}
        done["idea"], done["person"] = bool(self.draft.get("idea")), bool(self.draft.get("name"))
        return {
            "keeper": self.keeper,
            "chapters": [{"id": key, "label": label, "done": done[key], "slots": self.chapters[key]} for key, label in CHAPTERS],
            "lists": self.lists(), "missing": self.missing, "dropped": self.dropped,
        }
