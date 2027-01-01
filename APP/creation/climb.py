"""Levelling up: the walk of creation, begun where a finished character stands and ended one or more levels higher.

A draft of it is {id: the character, level: the level to reach, choices: only what is new}. What it writes are the same rows of
the growth record that creation writes, so a level can be taken back in the same way however it was gained.
"""
from __future__ import annotations

from random import Random
from typing import Any

import path_keys
from character_creation import feature_choices
from combat import immortal, manuals, table_advance, table_foundation, table_growth, table_method
from combat.realm_bands import TOP
from combat.table_levelup import entered_subpaths

from app.core import canonical_json

from . import gu, sheet as sheets
from .dice import Dice
from .forging import Design, Forge
from .immortal import Workshop
from .menus import line
from .walk import Walk

# What each choice is for, in one sentence. A lasting choice of one feature shows its own printed prompt instead.
PURPOSE = {
    "advance_path": "You keep more than one fire. Each step feeds one of them, and the others wait where they are.",
    "second_path": "A second Path begins at level 1, with a pool of its own, and rises beside the others.",
    "raise": "It brings its features, its Subpath and a larger pool, and nothing that comes with your own level.",
    "method": "The Method feeds your Paths, so it has to teach both of them.",
    "key": "Attacks, saves and power of this Path use this ability.",
    "subpath": "Your school within the Path. It gives features now and at levels 6, 10, 14, 18, 23 and 33.",
    "scar": "The mark the void leaves on you.",
    "foundation": "What your power stands on from now on.",
    "rise": "Raise one score by 2, two scores by 1, or take an Insight. From level 22 on, a Secret Inheritance may come instead.",
    "rise_ability": "The Insight raises one score too.",
    "training": "Up to five more arts, if you trained for them: talents of your Aspects, new Aspects, and what stands open in your journal.",
    "study": "The first technique out of each of five manuals costs you nothing. Any other takes the place of one of the extra arts. You can do it just as it is written, and in no other way.",
    "bonus": "A new Aspect brings one of its talents.",
    "talent": "One new talent from an Aspect you know.",
    "gift": "Your version of the Aspect brings this talent.",
    "joined": "One Gu leads with an Action. Each other kind adds its Part.",
    "forged": "Moves nobody else has, made from the arts you know.",
    "immortal": "An ability you have, raised by a Dao. One comes with each level from 15 on.",
}


TIMETABLE = ("subpath_feature", "ability_score_improvement_or_cultivation_insight")  # rows of a Path that only say a choice is due
FITTING = 16  # so many of the fitting options are told to the AI
INSIGHTS = 8  # so many come to somebody at one rise


WAITED = "One for this level, and those that have waited until your Aspects had more to teach."
LABELS = {"rise": "Ability scores or an Insight", "training": "Extra arts", "study": "Techniques from your manuals", "talent": "A new talent"}  # the level stands beside them


def fires(sheet: dict[str, Any]) -> dict[str, int]:
    """Whoever came late to the spring raises one Path at a time: the level each of them would reach, the lowest first."""
    if "spring" not in sheet["path_and_subpath"]:
        return {}
    return {path_id: stood + 1 for path_id, stood in sorted(table_advance.path_levels(sheet).items(), key=lambda row: row[1]) if stood < TOP}


def fed(sheet: dict[str, Any], choices: dict[str, list[str]]) -> str | None:
    """The one that rises now."""
    return next(iter(choices.get("advance_path") or fires(sheet)), None)


class Best(Dice):
    """Always the option that fits best, so that the same character gets the same advice."""

    def __init__(self) -> None:
        super().__init__(0)

    def one(self, options: list[dict[str, Any]], weight: Any = lambda row: 1.0) -> dict[str, Any]:
        return max(options, key=weight)


class Climb(Walk):
    """``now`` is the character as it stands: its ``base``, its growth record ``saved``, the ``sheet`` they make, and the ``ways`` that stand open in its journal (ways.py)."""

    def __init__(self, rules: Any, now: dict[str, Any], draft: dict[str, Any], dice: Any = None, quiet: bool = False) -> None:
        self.now, self.sheet, self.rows, self.told = now, now["sheet"], [], []
        self.fed = fed(self.sheet, draft["choices"])
        super().__init__(rules, rules.menus, draft, dice, quiet=quiet)
        if sheets.made(draft, "joined"):
            self.settle("joined", self.joined())
        if sheets.made(draft, "forged"):
            self.settle("forged", self.smith())
        if sheets.made(draft, "immortal"):
            self.settle("immortal", self.workshop())

    @property
    def keeper(self):
        """Whether these levels are levels of Gu alone."""
        return self.fed == gu.PATH if self.fed else super().keeper

    def steps(self) -> None:
        self.stand()
        stands, first = self.have["cl"], self.have["cl"] + 1
        self.unanswered()
        if self.fed:
            self.feed()
        else:
            self.paths_apart(min(first, self.level))
            if not self.keeper:
                self.second_path(min(first, self.level))
        if self.level == stands:  # no level of its own, only its Paths move
            self.walk_paths(stands, climbs=False)
            if self.keeper:
                self.keep()
        for cl in range(first, self.level + 1):
            self.grow(cl)
        if not self.keeper:
            self.versions(first - 1)
        elif self.kept < 15 <= self.stood[gu.PATH]:
            self.slot("path", "second_heart", "Second Heart Gu", [
                {"id": str(i), "name": f"{gu.KINDS[row['kind']]['name']} · {row['temper']}"}
                for i, row in enumerate(self.sheet["gu"]) if not row["heart"]], level=15)
        self.craft()

    def stand(self) -> None:
        """Everything the character has already."""
        sheet, have = self.sheet, table_advance.known(self.sheet)
        block, foundation = sheet["aspects_and_talents"], sheet.get("foundation") or {}
        self.have.update({key: have[key] for key in ("cl", "pb", "paths", "aspects", "talents")})
        self.have["taught"] = self.now.get("taught", ())
        self.scores = dict(table_advance.current_scores(sheet))
        self.stood = table_advance.path_levels(sheet)
        self.kept = self.stood.get(gu.PATH, 0)
        self.schools = entered_subpaths(sheet)
        self.subpaths, self.insights = list(self.schools.values()), list(table_growth.insight_ids(sheet))
        self.features = list(sheet["path_and_subpath"]["path_feature_record_ids"])
        self.built = dict((sheet.get("path_and_subpath") or {}).get("feature_build_choices") or {})
        fields = {contract["acquisition"]["field"] for contract in feature_choices.contracts().values() if contract.get("acquisition")}
        self.taught = {field: list(block.get(field) or []) for field in fields}
        self.made = {"forged": len(have["forged"]), "immortal": len(immortal.designs(sheet))}
        if self.keeper:
            self.owned = {row["kind"] for row in sheet["gu"]}
            self.made["joined"] = len(sheet["path_and_subpath"].get("joined_moves", []))
        self.founded = table_foundation.possessed(sheet)
        self.choices = {"path": list(have["paths"]), "aspect": self.draft["aspect"] or block["aspect_record_ids"][:1], "method": [table_method.primary_id(sheet)],
                        **{f"key:{path_id}": [path_keys.sheet_key(sheet, path_id)] for path_id in have["paths"]}}
        self.books, self.studied = [row["id"] for row in sheet.get("manuals") or []], manuals.learned(sheet)
        self.opened = {row["id"] for row in sheet.get("manuals") or [] if row["learned"]}
        self.waiting = (self.now["saved"]["levels"] or [{}])[-1].get("waiting", 0)
        if self.founded:
            self.choices.update(foundation=[foundation["foundation_id"]])
        self.given = dict(self.choices)

    # ------------------------------------------------------------------ what lies open

    def seldom(self, record_id: str) -> bool:
        return self.now["story"] or super().seldom(record_id)

    def why_aspect(self, aspect_id: str, known_is_fine: bool = False) -> str | None:
        return super().why_aspect(aspect_id, known_is_fine) or ("You have not come across it yet." if aspect_id not in self.now["ways"] and self.seldom(aspect_id) else None)

    def why_talent(self, record_id: str, won: bool = False) -> str | None:
        return super().why_talent(record_id, won or record_id in self.now["ways"])  # out of the hands of somebody who had it, a secret one too

    def recorded(self, record_id: str) -> bool:
        row = self.menus.talents.get(record_id)
        return bool(row) and record_id in self.now["ways"] and row["aspect"] not in self.have["aspects"] and record_id not in self.have["talents"] and row["minimum"] <= self.have["cl"]

    def versions_of(self, aspect_id: str) -> list[dict[str, Any]]:
        return [row for row in super().versions_of(aspect_id) if row["id"] in self.now["ways"] or not self.seldom(row["id"])]

    def insights_at(self, cl: int, why: Any) -> list[dict[str, Any]]:
        """In the Story the few that come to this character at this level, the same ones each time: rather those for its Aspects and its key ability. And the one it has taken."""
        best, rows = Best(), [row for row in super().insights_at(cl, why) if why(row["id"]) is None]
        if not self.now["story"]:
            return rows

        def comes(row: dict[str, Any]) -> float:
            suits = best._rise(self, "", row) * (4 if self.have["aspects"] & {*self.menus.insights[row["id"]]["record"]["owning_canonical_aspect_ids"]} else 1)
            return Random(f"{self.draft['id']} {cl} {row['id']}").random() ** (1 / suits)

        few = sorted(rows, key=comes, reverse=True)[:INSIGHTS]
        return few + [row for row in rows if row["id"] in self.wanted.get(f"rise:{cl}", ()) and row not in few]

    def talent_slot(self, chapter: str, name: str, label: str, cl: int, aspect_id: str | None = None, **more: Any) -> None:
        """The talent that a level brings waits while the known Aspects have none left, and comes with the first level at which they do."""
        if not aspect_id:
            waited, needs = self.waiting, min(self.waiting + 1, sum(self.why_talent(key) is None for key in self.near()))
            self.waiting += 1 - needs
            if not needs:
                self.told.append({"label": LABELS["talent"], "name": "waits until you know an Aspect that has one for you", "level": cl})
                return
            more = {"needs": needs, **({"line": WAITED} if waited else {})}
        super().talent_slot(chapter, name, label, cl, aspect_id, **more)

    # ------------------------------------------------------------------

    def unanswered(self) -> None:
        """Lasting choices that something the character has still waits for."""
        for key in feature_choices.owed(self.sheet):
            self.pick_feature("path", {"canonical_id": key, "display_name": feature_choices.feature_name(key)}, self.have["cl"])
        for row in feature_choices.acquisition_menu(self.sheet):
            self.pick_learning(row["feature_id"], feature_choices.contracts()[row["feature_id"]], self.have["cl"])

    def feed(self) -> None:
        """One Path takes this step. The character rises with it only once it stands above all the others."""
        self.one_or_ask("path", "advance_path", "Which Path grows", [
            {"id": path_id, "name": path_keys.path_name(path_id), "line": f"Level {level - 1} to {level}"} for path_id, level in fires(self.sheet).items()], usual=True)
        for path_id, stood in self.stood.items():
            self.choices[f"raise:{path_id}"] = [str(stood + (path_id == self.fed))]

    def paths_apart(self, cl: int) -> None:
        """How far each of several Paths comes. One that stands lower stays there and one at the top rises with the character, unless
        something else is chosen; one of them has to rise. ``aside``: no screen on the page before somebody asks for it by these words."""
        rising = [path_id for path_id, stood in self.stood.items() if stood == self.have["cl"] < self.level]
        for path_id, stood in self.stood.items():
            slot, name = f"raise:{path_id}", path_keys.path_name(path_id)
            if stood < self.have["cl"]:
                self.slot("path", slot, f"{name}, now at level {stood}", [{"id": str(level), "name": f"Level {level}"} for level in range(stood + 1, self.level + 1)], optional=True, level=cl)
            elif len(rising) > 1 and self.slot("path", slot, name, [{"id": str(level), "name": f"Stays at level {level}"} for level in range(stood, self.level)],
                                               optional=True, level=cl, line="It rises with you, unless you choose where it stays.", aside=f"{name} stays behind"):
                rising.remove(path_id)

    def second_path(self, cl: int) -> None:
        """Another Path joins by a Method that teaches it beside those the character walks."""
        paths, method_id = self.have["paths"], self.choices["method"][0]
        teaches = {row["id"]: set(row["paths"]) for row in self.menus.methods}
        records = self.rules.authority.methods

        def ways(path_id: str) -> list[dict[str, Any]]:
            return [row for row in self.menus.methods if teaches[row["id"]] == {*paths, path_id} and table_method.status(self.sheet, records[row["id"]])["legal"]]

        fresh = [row for row in self.menus.paths if row["id"] != gu.PATH and row["id"] not in paths and (row["id"] in teaches.get(method_id, ()) or ways(row["id"]))]
        if not fresh:
            return
        for path_id in self.slot("path", "second_path", "Another Path", fresh, optional=True, level=cl, aside="Walk another Path too"):
            if path_id not in teaches.get(method_id, ()):
                if not self.one_or_ask("path", "method", "The Method that teaches both", ways(path_id), level=cl):
                    return
                self.choices["old_method"] = [method_id]
            name = path_keys.path_name(path_id)
            if not self.one_or_ask("path", f"key:{path_id}", f"Key ability for {name}", [{"id": key, "name": path_keys.ABILITY_NAMES[key]} for key in path_keys.key_options(path_id)], level=cl):
                return
            self.have["paths"] = [*paths, path_id]

    def makes(self, kind: str, label: str, needs: int, **more: Any) -> None:
        """One screen with the builder of these arts (static/tabletop/designs.js), while there is room for another."""
        if needs > self.made[kind]:
            super().makes(kind, label, needs - self.made[kind], line=PURPOSE[kind], options=[], best=[], fits=[], **more)
            self.rows.append(self.chapters["arts"][-1])

    def joined(self):
        stock = [dict(row) for row in self.sheet["gu"]]
        if second := self.choices.get("second_heart"):
            stock[int(second[0])].update(heart=True, awake=True)
        land = self.sheet.get("land")
        for cl in range(max(21, self.kept + 1), self.stood[gu.PATH] + 1):
            land = gu.growing(land, self.choices, cl)
        return gu.Joined(self.stood[gu.PATH], stock, self.have["talents"], land)

    def smith(self) -> Forge:
        """Where the character forges once it has the new levels."""
        return sheets.forge_kept(self.rules, *self.beside({}), self.draft["id"])

    def workshop(self) -> Workshop:
        """Where it raises its Immortal Arts, with the techniques of the new levels."""
        forged = sheets.made(self.draft, "forged")
        return sheets.workshop_kept(self.rules, *self.beside({"forged": forged}), forged)

    def beside(self, designs: dict[str, list[Design]]) -> tuple[str, Any]:
        """The character with the new levels and only these designs: a key for it, and how it is made."""
        draft = {**self.draft, "designs": designs}
        return (canonical_json([draft["id"], draft["level"], self.record(), len(self.now["saved"]["levels"]), self.made, designs]),
                lambda: climbed(self.rules, self.now, self, draft)[0])

    @property
    def forged(self) -> list[Design]:
        """The techniques it has made before."""
        return [self.smith().design_of(row) for row in table_advance.known(self.sheet)["forged"]]

    def have_made(self, kind: str) -> list[Design]:
        """What it made before and what this draft adds."""
        return [*(self.forged if kind == "forged" else immortal.designs(self.sheet)), *sheets.made(self.draft, kind)]

    def due(self) -> int:
        """How many more techniques a character of this level has usually made."""
        return Dice.forged(self.level) - self.made["forged"] - len(sheets.made(self.draft, "forged"))

    # ------------------------------------------------------------------ as screens

    def one_or_ask(self, chapter: str, name: str, label: str, options: list[dict[str, Any]], **more: Any) -> list[str]:
        if len(options) == 1:
            self.told.append({"label": label, "name": options[0]["name"], "level": more.get("level")})
        return super().one_or_ask(chapter, name, label, options, **more)

    def show(self, chapter: str, name: str, label: str, picked: list[str], options: list[dict[str, Any]], needs: int, why: Any, optional: bool, shared: str | None, **extra: Any) -> list[str]:
        """One screen: only what may be taken, and what the rules of thumb would take."""
        super().show(chapter, name, label, picked, options, needs, why, optional, shared, **extra)
        if self.quiet:
            return picked
        row = self.chapters[chapter][-1]
        for gone in ("list", "more", "group"):
            row.pop(gone, None)
        row["options"] = [option for option in options if option["id"] in picked or why(option["id"]) is None]
        kind = name.split(":")[0]
        if kind == "rise":
            row["options"] = [{**option, "group": "Ability scores" if ":" in option["id"] else option.get("group", "Insights")} for option in row["options"]]
        row["label"] = f"{needs} new talents" if kind == "talent" and needs > 1 else LABELS.get(kind, label)
        row.setdefault("line", PURPOSE.get(kind, ""))
        row.update(self.advice(name, row["options"], needs, optional))
        self.rows.append(row)
        return picked

    def advice(self, name: str, options: list[dict[str, Any]], needs: int, optional: bool) -> dict[str, list[str]]:
        """What the rules of thumb would take, and the first few options in the order they fit."""
        best, kind = Best(), name.split(":")[0]
        fitting = options
        if kind == "rise":
            plus = best.rise(self, self.scores, [row["id"] for row in options]).partition(":")[2]
            needs = 2 if plus == "1" else 1
            options = [row for row in options if row["id"].partition(":")[2] == plus]
            fitting = sorted((row for row in fitting if row["id"].partition(":")[2] in (plus, "")), key=lambda row: ":" in row["id"])
        weigh = getattr(best, f"_{kind}", lambda *_: 1.0)
        if kind == "study":  # out of each manual the one that fits best, as many as cost nothing
            if free := {row["book"]: row for row in sorted(options, key=lambda row: weigh(self, name, row)) if not manuals.price(self.opened, [row["book"]])}:
                options = [*free.values()]
            needs, optional = len(free) - manuals.price(self.opened, [*free]) or 1, False
        return {"best": best.pick(self, name, options, needs, optional) or best.pick(self, name, options, 1, False),
                "fits": [row["id"] for row in sorted(fitting, key=lambda row: weigh(self, name, row), reverse=True)[:FITTING]]}

    def train(self, cl: int) -> None:
        at = len(self.rows)
        super().train(cl)
        if self.quiet:
            return
        row = self.rows.pop()  # asked before the first talent of an Aspect it brings
        self.rows.insert(at, row)
        arts = [self.menus.talents[key]["option"] for key in self.near() if self.why_talent(key) is None]
        arts += [{**self.option(key), "group": f"Out of your journal: {self.option(key)['group']}"} for key in sorted(self.now["ways"]) if self.recorded(key)]
        aspects = [{**one, "group": "New Aspects"} for one in self.menus.aspects if self.why_aspect(one["id"]) is None]
        row["options"] = [*(self.option(key) for key in row["picked"]), *sorted(arts, key=lambda one: one["group"]), *aspects]
        best = Best()
        arts.sort(key=lambda one: best._talent(self, "", one), reverse=True)
        aspects.sort(key=lambda one: best._aspect(self, "", one), reverse=True)
        row["best"] = list(filter(None, [best.train(self, cl)]))
        row["fits"] = [one["id"] for one in [*arts[:FITTING - 4], *aspects[:4]]]

    def option(self, key: str) -> dict[str, Any]:
        return self.menus.talents[key]["option"] if key in self.menus.talents else {**next(row for row in self.menus.aspects if row["id"] == key), "group": "New Aspects"}

    # ------------------------------------------------------------------ what came of it

    def new(self) -> dict[str, list[str]]:
        """What was chosen on the way, without what the character had."""
        return {name: picks for name, picks in self.choices.items() if self.given.get(name) != picks}

    def record(self) -> dict[str, list[str]]:
        """What the growth record reads: the new choices, with the Paths and the Method they stand on."""
        assumed = {name: picks for name, picks in self.assumed.items() if name not in self.choices}
        made = {**assumed, **{name: self.given[name] for name in ("path", "method")}, **self.new()}
        if not {*made.get("second_path", ())} <= {*self.have["paths"]}:
            del made["second_path"]  # it joins once its Method and key ability are known
        return made


def climbed(rules: Any, now: dict[str, Any], walk: Climb, draft: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """The character with the new levels, and its growth record."""
    draft = {**(draft or walk.draft), "choices": walk.record(), "gu": now["sheet"].get("gu")}
    span = range(min(draft["from"] + 1, draft["level"]), draft["level"] + 1)
    sheet, table = sheets.with_own_arts(rules, draft, draft["id"], now["base"], lambda own: sheets.levels(
        rules, now["saved"], draft["choices"], span, walk.schools, own, climbs_from=(draft["from"], table_advance.path_levels(now["sheet"]))))
    return table_advance.memorized(sheet), table


def look(rules: Any, now: dict[str, Any], draft: dict[str, Any]) -> dict[str, Any]:
    """The screens of these levels, and what comes with them by itself."""
    walk = Climb(rules, now, draft)
    after, table = climbed(rules, now, walk)
    brings = [{"level": row["cl"], "features": [{"id": each["id"], "name": each["name"], "line": line(rules.menus.text(each["id"])["text"])} for each in row["features"] if not each["id"].endswith(TIMETABLE)]}
              for row in table["levels"][len(now["saved"]["levels"]):]]
    old, new = sheets.summed(now["sheet"]), sheets.summed(after)
    rises = [["Hit points", old["hit_points"]["maximum"], new["hit_points"]["maximum"]], ["Proficiency bonus", old["proficiency_bonus"], new["proficiency_bonus"]]]
    had = {pool["name"]: pool["maximum"] for pool in old["resources"]}
    rises += [[pool["name"], had.get(pool["name"], 0), pool["maximum"]] for pool in new["resources"]]
    return {"steps": walk.rows, "told": walk.told, "missing": walk.missing, "dropped": walk.dropped, "choices": walk.new(), "designs": walk.draft["designs"], "brings": brings,
            "rises": [{"label": label, "from": was, "to": now} for label, was, now in rises if was != now]}


def fill(rules: Any, now: dict[str, Any], draft: dict[str, Any]) -> dict[str, Any]:
    """Every choice that is still open, made as fits the character best."""
    walk = Climb(rules, now, draft, Best())
    filled = {**walk.draft, "choices": walk.new()}
    if walk.keeper:
        return filled
    if "forged" not in draft["designs"] and walk.due() > 0:
        smith = walk.smith()
        filled["designs"] = {**filled["designs"], "forged": smith.sketches(walk.due(), Random(draft["id"]), walk.forged)}
    if "immortal" not in draft["designs"] and draft["level"] - 14 > walk.made["immortal"]:
        walk.draft, have = filled, immortal.designs(now["sheet"])
        filled["designs"] = {**filled["designs"], "immortal": walk.workshop().compose(draft["level"] - 14, Random(draft["id"]), have)[len(have):]}
    return filled
