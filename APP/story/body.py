"""The body of whoever has awakened: a character of the game's own, the same one that fights on the board.

Whatever the rules say about them is read from their character sheet. The Story keeps only what happens to them from day to day:
the wounds, the spent qi, the attainment, the days of practice. A mortal has no such sheet yet; ``mortal.body`` is theirs.
"""
from __future__ import annotations

from concurrent.futures import Future
from functools import lru_cache
from pathlib import Path
import random
import re
import time

from character_creation import feature_choices
from combat import aspect_versions, creatures, immortal, manuals, portraits, table_advance, table_foundation, table_method
from combat.tabletop import TabletopError
from creation.climb import Climb
from creation.dice import Dice
from creation.forging import Forge
from creation.immortal import Workshop
from creation.leveling import Leveling
from creation.make import make
from creation.walk import Walk, level_features
from creation.ways import Ways
from factory_authoring import path_access
from factory_authoring.owner_items import OwnerItemStore
from non_aspect_authority import foundation_features, foundation_mechanics
from path_keys import key_options, sheet_key
from . import arena, arts, dao, forming, mind, mortal, own, peoples, scars, treasures


ROLLED = re.compile(r"^[\w ]+ Attack Roll: .*? Hit: [^.]* damage[.,]? ?")  # how a beast's attack is printed: its numbers are for the board
SEEN = " Everybody there sees it, friend and foe, and it leaves nobody as they were."


SLOW = re.compile(r"\ba (?:week|season)\b|^Spend a winter\b")  # what mends a Foundation, but takes longer than the days that the Story gives a wound


@lru_cache(maxsize=None)
def _foundation(key: str, level: int = forming.GATE) -> dict:
    """A Foundation in the Bible's words: what it is, what it says of itself, how deep it goes at a level and what it does there, how it is strained, and what mends it."""
    record = foundation_mechanics.verified_foundation_records()[key]
    stage = foundation_mechanics.stage_at(record["stage"], level)
    text = foundation_mechanics.foundation_bible_section(record).text
    [(strain, feels)] = re.findall(r"\*\*Strains:\*\*\n  - \*\*(.+?):\*\* (.+)", text)
    return {"id": key, "name": record["display_name"], "grade": record["grade"], "about": arts.plain(foundation_mechanics.foundation_summary(record)), "saying": next(iter(re.findall(r"^> \*(.+)\*$", text, re.M)), ""),
            "stage": stage, "does": [{"name": each["name"].removeprefix(f"{each['stage']}: "), "text": (says := arts.plain(each["fields"]["Effect"])), "about": arts.short(says, each["name"]) + SEEN * (each["stage"] == "Perfected")} for each in foundation_features.features_for_stage(key, stage)],
            "strain": {"name": strain, "feels": feels}, "mends": [f"{name}. {how}" for name, how in re.findall(r"^- \*\*Repair: (.+?):\*\* (.+)", text, re.M) if not SLOW.search(how)]}


def power(one: dict, world=None) -> str:
    """What their calling has demanded of them, wherever the player stands."""
    data = one["data"]
    rank = " ".join(str(data.get(key, "")) for key in ("rank", "office", "seat", "title", "house"))
    role = f"{one['name']} {rank} {one['about']}".lower()
    if re.search(r"\b(failed|dropout|dropped out|cast out|expelled|washed out|never (got|rose|made it) (any )?f[au]rther)\b", role):
        return "supporting"
    crew = world.setting("crews", {}).get(data["band"], {}) if world and "band" in data else {}
    if data.get("rules") or "seeks" in data or one["id"] in (crew.get("boss"), crew.get("second")) or re.search(
            r"\b(head|sect master|[pm]atriarch|elder(?! (brother|sister|son|daughter|cousin))|captain|court (wizard|mage)|(?:paid|hired|bounty) hunter|champion|commander|commands|general|boss|chief)\b", role):
        return "rival/boss"
    return "heroic"


def _id(path: str) -> str:
    return "tianxia.path." + mortal.slug(path)


def _forms(sheet: dict, key: str) -> list[dict]:
    """What an art or a Way leaves open of itself. What a Way trains somebody in stands apart (``Bodies.offer``)."""
    return [row for row in feature_choices.acquisition_menu(sheet, key) if "gift" not in feature_choices.contracts()[row["feature_id"]]]


def _path(sheet: dict) -> list[str]:
    """What the path has brought, and where that left a choice, what they have chosen."""
    path = sheet["path_and_subpath"]
    chosen = lambda key: f"{key.replace('.second_', '.')}#{path['feature_build_choices'].get(key, {}).get('choice')}"
    return [chosen(key) if arts.printed(chosen(key)) else key for key in path["path_feature_record_ids"]]


@lru_cache(maxsize=None)
def _peoples() -> dict[str, str]:
    """The peoples with a body of their own, by what one calls them: a tank naga before a naga. A half-spirit or a yao fights as anybody does who has a sheet."""
    names = {one["name"].lower().replace("ā", "a").replace("’", "'"): key for key, one in creatures.beast.PEOPLES.items() if one["family"] != "wayfarers"}
    return {name: names[name] for name in sorted(names, key=len, reverse=True)}


def frame(one: dict) -> dict | None:
    """What makes the body of somebody who has no human one: of a beast, or of a cultivator of another people. That stands on the page of their town, or in the first words about them."""
    own = one["data"]
    if "beast" in own:
        return own["beast"]
    if not own.get("level") or one["kind"] != "person":
        return None
    if own.get("is") in creatures.beast.DESERT:
        return {"animal": own["is"], "core": "base"}
    first = re.split(r",| of | who | with ", one["about"].lower())[0]
    kin = own.get("is") or next((key for name, key in _peoples().items() if re.search(rf"\b{name}\b", first)), "")
    if kin not in _peoples().values():
        return None
    suits = [each for each in creatures.beast.choices_for(kin) if creatures.beast.METHODS[creatures.beast.DAOS[each]["method"]]["path"] == own.get("path", "").partition(" ")[0]]  # what their kin practise on this path
    return {"animal": kin, "core": "base", "cl": own["level"], "seed": one["id"], "dao": suits[one["id"] % len(suits)] if suits else None}


def _born(build: dict, level: int) -> dict:
    """What such a body brings to a fight: its powers, as the game master is told of them. A bite that does nothing but hurt needs no words."""
    says = {row["name"]: arts.short(ROLLED.sub("", row["text"]), row["name"]) for row in creatures.sheet(build)["own_abilities"].values()}
    return {"level": level, "walks": (), "arts": [], "raised": [], "learned": {}, "versions": [], "own": [{"key": name, "name": name, "aspect": None, "about": about} for name, about in says.items() if about.strip(".")]}


def _versions(options: list[dict]) -> dict[str, list[dict]]:
    """The versions still open, by Way, with the arts that would close each one."""
    held = aspect_versions.held(row["id"] for row in options)
    ways = {}
    for row in options:
        version = held[row["id"]]
        ways.setdefault(version["aspect_id"], []).append({**row, "never": version["version"].get("never", [])})
    return ways


NONE_MADE = {"forged": []}  # what a level brings holds none: in the Story they are made one by one, in days (own.py)


def _choices(level: int, chosen: dict[str, list[str]]) -> dict[str, list[str]]:
    """What is chosen on the way to a level. A player gets only the arts their levels give, and nobody enters a second path
    or takes up a version of an Aspect without being asked."""
    return {"second_path": [], "versions": [], **{f"training:{number}": [] for number in range(1, level + 1)}, **chosen}


class Bodies:
    def __init__(self, state, tabletop):
        self.state, self.table, self.owned = state, tabletop, OwnerItemStore(tabletop.combat.userdata_root / "owner_items")
        self.arena = arena.Arena(state.combat)
        self.ways = Ways(state.settings.data_dir / "ways")  # everybody's cultivation journal (journal.py)

    def _sheet(self, project: str) -> dict:
        return self.state.combat._factory_owner_sheet(project)

    def of(self, one: dict) -> dict:
        """What this player's character is and can do."""
        if "project" not in one["data"] and "beast" not in one["data"]:
            return mortal.body(one["data"])
        if build := frame(one):
            return _born(build, one["data"]["level"])
        sheet = self._sheet(one["data"]["project"])
        have, stats, held = table_advance.known(sheet), sheet["ability_scores_and_statistics"], sheet["aspects_and_talents"]
        learned = [held["background_talent_record_id"], *held["learned_talent_record_ids"]]
        versions = aspect_versions.held(learned)
        learned = [key for key in learned if key not in versions]
        pools = {row["name"]: row.get("max", row.get("maximum")) for row in stats["primary_resource"].get("definitions") or [stats["primary_resource"]]}
        rose, scores = table_advance.path_levels(sheet), table_advance.current_scores(sheet)
        paths = {path: {"level": rose[key], "key": sheet_key(sheet, key), "pool": dao.PATHS[path]} for path, key in sorted(((path, _id(path)) for path in dao.PATHS), key=lambda each: each[0] != one["data"]["path"]) if key in have["paths"]}  # the one they woke to comes first
        proper = [arts.art(key)["aspect"] for key in set(learned) - set(sheet.get("memorized_from_manuals", ()))]  # what they know out of a book alone has not made them better at its Way
        return {"level": have["cl"], "pb": have["pb"], "hp": stats["hit_points"]["maximum"], "die": max(dao.PATH_TABLE[key]["hit_die"] for key in have["paths"]),
                "paths": paths, "pools": {row["pool"]: pools[row["pool"]] for row in paths.values()}, "key": max((row["key"] for row in paths.values()), key=scores.get), "scores": scores,
                "skills": {row["skill"]: row["bonus"] for row in stats["skills"]}, "method": sheet["method"]["display_name"], "learned": {aspect: proper.count(aspect) for aspect in sorted(have["aspects"])}, "walks": (walks := (tuple(have["paths"]), tuple(held["cultivation_insight_record_ids"]))),
                "versions": [row for key, version in versions.items() for row in self.state.creation.rules().menus.versions[version["aspect_id"]] if row["id"] == key],
                "arts": [*_path(sheet), *feature_choices.picked_components(held), *learned],
                "written": {row["id"]: row["book"] for row in sheet.get("manuals", ()) if "book" in row},
                "books": {row["id"]: row.get("missing") for row in sheet.get("manuals", ())}, "techniques": arts.techniques(sheet, pools),
                "own": [own.read(smith, design, walks) for smith, made in [self.smith(one)] for design in made] if have["forged"] else [],
                "raised": [own.raised(shop, design, walks) for shop in [Workshop(sheet)] for design in high if shop.art(design)] if (high := immortal.designs(sheet)) else [],
                "insights": [(row["name"], row["text"]) for row in table_advance.normalized(self.table.buttons.get(one["data"]["project"]).get("advancement"))["insights"]],
                "open": (new := self._open(have)), "asks": {key: asks for key in new if (asks := self._asks(sheet, key))}, "met": self.ways.of(one["data"]["project"]), "foundation": _foundation(sheet["foundation"]["foundation_id"], have["cl"]) if table_foundation.possessed(sheet) else None}

    def drawn(self, one: dict) -> tuple[Path, str] | None:
        """The picture that the player has of their character on the sheet, and how they look in it."""
        try:
            project = one["data"].get("project")
            return self.table.picture_path(project), self.table.buttons.get(project).get("token_look") or portraits.described(self._sheet(project))
        except TabletopError:
            return None  # none yet

    def _asks(self, sheet: dict, key: str) -> list[dict]:
        """What an art or a Way leaves to whoever learns it: one of these."""
        does = self.state.creation.rules().menus.does
        return [{"id": form["id"], "name": form["name"], "text": does(form["id"]).get("line", "")} for row in _forms(sheet, key) for form in row["options"]]

    def _firsts(self, aspect: str, arts: list[str], sheet: dict) -> dict[str, list[dict]]:
        """Those of these arts that a new Way may begin with, each with what it leaves open of the Way."""
        begin = feature_choices.first_talents(aspect, [form["id"] for form in self._asks(sheet, aspect)], [key for key in arts if not feature_choices.acquisition_menu({}, key)])
        return {art: self._left(aspect, art, sheet) for art in begin}

    def _left(self, aspect: str, art: str, sheet: dict) -> list[dict]:
        """The forms of a Way that somebody who begins it with this art has to choose from, if there is more than one."""
        forms = self._asks(sheet, aspect)
        fits = [form for form in forms if art in feature_choices.begins(form["id"])] or forms
        return fits if len(fits) > 1 else []

    def _open(self, have: dict) -> list[str]:
        """The arts that somebody who has all this can learn now."""
        return [row["canonical_talent_id"] for row in self.table._catalog_talents()
                if row.get("owning_canonical_aspect_id") in have["aspects"] and row["canonical_talent_id"] not in have["talents"]
                and not row.get("automatic_grant") and not row.get("background_only") and table_advance.talent_status(row, have)["legal"]
                and not path_access.blocked(row["canonical_talent_id"], have["paths"], owned_ids=have["talents"], learned=have["aspects"])]

    def _lasts(self, have: dict) -> bool:
        """Whether somebody who wakes with this finds two arts to begin with and one more at every level of the first two realms. Some Aspects have very few."""
        got = set(have["talents"])
        for level in range(2, mortal.BEGIN[2]):
            while new := self._open({**have, "cl": level, "talents": got}):
                got.update(new)
            if len(got) - len(have["talents"]) <= level:
                return False
        return True

    # Waking

    def offer(self, background: str, ways: list[str], trained: list[str] = ()) -> dict:
        """What there is to choose when somebody of this background wakes: an art of their home, with its Aspect, and on each path of a
        way the first arts of its Aspect, with those homes that leave enough arts to grow on: two at the waking, and one for every level.
        ``asks``: what a home leaves open of its Aspect, and by path what an art leaves open. And what each of these Aspects can train
        somebody in who is ``trained`` in this already."""
        menus = self.state.creation.rules().menus
        homes = menus.routes("tianxia.background." + mortal.slug(background))
        sheet = lambda aspects, path: {"identity": {"path_ids": [_id(path)] if path else []}, "aspects_and_talents": {"aspect_record_ids": list(aspects)}}
        sole = lambda aspects, path: {forms[0]["id"] for aspect in aspects if len(forms := self._asks(sheet(aspects, path), aspect)) == 1}  # nothing to choose: they have that one
        new = lambda aspects, *arts, path=None: {"cl": 1, "pb": 2, "paths": [_id(path)] if path else [], "path_id": None, "aspects": set(aspects), "talents": {*arts, *sole(aspects, path)}, "forged": []}
        rows = {row["canonical_talent_id"]: row for row in self.table._catalog_talents()}
        homes = [{"id": one["background_talent_choice_id"], "name": one["background_talent_display_name"], "way": self.table._aspect_names()[one["canonical_aspect_id"]], "aspect": one["canonical_aspect_id"], "art": one["canonical_talent_id"],
                  "arts": {path: self._open(new([one["canonical_aspect_id"]], path=path)) for path in dao.PATHS}, "asks": {path: self._left(one["canonical_aspect_id"], one["canonical_talent_id"], sheet([one["canonical_aspect_id"]], path)) for path in dao.PATHS}} for one in homes
                 if table_advance.talent_status(rows[one["canonical_talent_id"]], new([one["canonical_aspect_id"]]))["legal"]]  # one of them needs a higher level
        trains = lambda aspect, path: [{"id": key, "name": contract["name"], "options": [{"id": option["id"], "name": option["name"]} for option in left]}
                                       for key, contract in feature_choices.contracts().items() if "gift" in contract and contract["source_id"] == aspect
                                       if len(left := feature_choices.open_gifts(contract, trained, [_id(path)], ())) > 1]
        for home in homes:
            home["trains"] = {path: trains(home["aspect"], path) for path in dao.PATHS}
        grown = lambda way, path: [home["id"] for home in homes if self._lasts(new([dao.every()[way]["record"], home["aspect"]], home["art"], path=path))]
        ways = {way: {path: {"arts": (begin := self._open(new([dao.every()[way]["record"]], path=path))), "firsts": self._firsts(dao.every()[way]["record"], begin, sheet([dao.every()[way]["record"]], path)), "trains": trains(dao.every()[way]["record"], path), "homes": left} for path in dao.PATHS if path_access.can_learn(dao.every()[way]["record"], [_id(path)], taught=True) and (left := grown(way, path))} for way in ways}
        every = {path: {key for row in [home["arts"] for home in homes] for key in row[path]}.union(*(row[path]["arts"] for row in ways.values() if path in row)) for path in dao.PATHS}
        return {"homes": homes, "ways": ways, "asks": {path: {key: asks for key in keys if (asks := self._asks(sheet([rows[key]["owning_canonical_aspect_id"]], path), key))} for path, keys in every.items()}}

    def build(self, one: dict, home: str, method: str, learned: list[str], kit: str, picks: dict, trains: list[str] = ()) -> str:
        """Make the character of somebody who awakens, out of everything the player chose: with an art, after "=", what it left open. The dice take what the Story has no question for.
        ``trains``: what the new Aspects train them in, each as its key, "=" and the choice."""
        data, paths, insight = one["data"], sorted(dao.methods()[method]["paths"], key=lambda path: path != one["data"]["path"]), "tianxia.origin_insight." + mortal.slug(one["data"]["insight"]["name"])
        raised, (home, _, kept), (first, _, form), (second, _, which) = mortal.raised_by(data), *(art.partition("=") for art in (home, *learned))
        way, menus = dao.aspects()[data["aspect"]]["record"], self.state.creation.rules().menus
        taught = next(one["canonical_aspect_id"] for one in menus.routes("tianxia.background." + mortal.slug(data["background"])) if one["background_talent_choice_id"] == home)
        left = {f"pick:{row['feature_id']}": [pick] for owner, pick in ((taught, kept), (way, form), (second, which)) if pick for row in _forms({}, owner)}
        return self._make(one["name"], data["aspect"], 1, {
            "path": [_id(path) for path in paths], **{f"key:{_id(path)}": [mortal.key({**data, "path": path})] for path in paths}, "method": [method], "aspect": [way], **left, "aspect_talent": [first], "talent:1": [second], "versions": [],
            "background": ["tianxia.background." + mortal.slug(data["background"])], "background_talent": [home], "background_ability": [f"{key}:{more}" for key, more in raised.items()], "origin": [insight], "origin_skill": self._born_with(insight, data),
            "scores": [f"{key}:{score - raised.get(key, 0)}" for key, score in data["abilities"].items()], "kit": [kit], **peoples.chosen(data), **{f"pick:{key}": [which] for key, _, which in (each.partition("=") for each in trains)}, **{f"kit:{choice}": [str(pick)] for choice, pick in picks.items()}})

    def _make(self, name: str, concept: str, level: int, choices: dict[str, list[str]]) -> str:
        """A waking player has only what they chose, and what they brought from home."""
        none = [*(f"{slot}:{number}" for slot in ("training", "study") for number in range(1, level + 1)), "manuals", "treasure_weapon", "treasure_armor", "wondrous", "consumables", "bought"]
        return self.state.creation.make({"name": name, "idea": concept, "level": level, "power": "heroic", "choices": {**dict.fromkeys(none, []), **choices}})

    def _born_with(self, insight: str, data: dict) -> list[str]:
        """What their Origin Insight trained them in, which is the last thing a birth writes down. Where the Bible leaves it open
        ("one Service Trade") the birth has made it into something of its own, and the sheet keeps the Bible's word for it."""
        return [name for name in self.state.creation.rules().menus.origin_skills(insight) if name.casefold() == data["trained"][-1].casefold()]

    def end(self, one: dict) -> None:
        """Their character goes too: out of sight now, and for good when the game starts the next time."""
        if (project := one["data"].get("project")) and frame(one):
            (self.state.combat.characters_root / f"{project}.json").unlink()
        elif project:
            self.state.character_library_archives.archive(project)
            self.state.project_deletion_queue.request(project, requested_by="story", confirmation=project)

    def bears(self, one: dict, treasures: list[dict]) -> None:
        """The Bible's treasures that they carry are on their sheet, with as much of a pill or a charm as there is, and those they no longer have are off it. So is what a strained Foundation does, a Core that has formed in them, and what a player's life has shown of them, by which the computer fights for them."""
        project, on = one["data"]["project"], one["data"].setdefault("bears", {})
        if one["data"].get("silent", "") != (silent := scars.strain(one)):
            self.table.strain_foundation(project, bool(silent))
            one["data"]["silent"] = silent
        if one["data"].get("cored", "") != (core := one["data"].get("core", {}).get("id", "")):
            self.table.change_core(project, core)
            one["data"]["cored"] = core
        if one["kind"] == "player" and "aspect" in one["data"] and one["data"].get("fights") != (by := dao.fights(one)):
            self.table.live_by(project, **by)
            one["data"]["fights"] = by
        has = {f"{item['id']} {item['data'].get('uses', '')}".strip(): item["data"] for item in treasures if "dose" not in item["data"]["treasure"] and item["data"]["treasure"]["kind"] not in ("strange", "map", "manual", "lot", "flags", "tongue", "slip")}
        for item in on.keys() - has.keys():
            self.owned.remove(project, on.pop(item))
        for item in has.keys() - on.keys():
            on[item] = self.owned.give(project, has[item]["treasure"], pieces=has[item].get("uses"))["item_uid"]

    # Growing

    def learn(self, one: dict, art: str) -> None:
        """``art``: its key, and "=" and what was chosen for it if it asks for something."""
        project, (art, _, which) = one["data"]["project"], art.partition("=")
        self.table.add_advancement(project, "talent", art, feature_choices={row["feature_id"]: which for row in feature_choices.acquisition_menu(self._sheet(project), art)})
        one["body"] = self.of(one)

    # Of their own making (own.py)

    def smith(self, one: dict) -> tuple[Forge, list[dict]]:
        """Where they make their own techniques, and the ones they have made."""
        project = one["data"]["project"]
        smith = self.table._forge(project, sheet := self._sheet(project))
        return smith, [smith.design_of(row) for row in table_advance.known(sheet)["forged"]]

    def makes(self, one: dict, design: dict) -> None:
        self.table.forge(one["data"]["project"], design, save=True)
        one["body"] = self.of(one)

    # Out of books, and from people who teach (manuals.py)

    def meets(self, one: dict, key: str, how: str, source: str) -> None:
        """Something goes into their journal: a Way, a version of one, or an art."""
        self.ways.write(one["data"]["project"], key, how, source)
        one["body"]["met"] = self.ways.of(one["data"]["project"])

    def notes(self, one: dict) -> list[dict]:
        """What the player has written in the journal themselves. It is on the character sheet as well."""
        return self.table.notes(one["data"]["project"])["notes"]

    def note(self, one: dict, text: str) -> None:
        """One more, or the one with this id struck out."""
        project = one["data"]["project"]
        self.table.delete_note(project, text) if any(note["id"] == text for note in self.notes(one)) else self.table.add_note(project, text)

    def studies(self, one, book, key="", torn=False):
        written = book if isinstance(book, dict) else None
        if written:
            book = written["id"]
        project = one["data"]["project"]
        saved = table_advance.normalized(self.table.buttons.get(project).get("advancement"))
        row = next((row for row in saved["manuals"] if row["id"] == book), None)
        if not row:
            row = {"id": book, "learned": []}
            saved["manuals"].append(row)
            if torn:
                row["missing"] = manuals.books()[book]["techniques"][-1]["id"]
        if written and len(written["techniques"]) > len(row.get("book", {}).get("techniques", [])):
            row["book"] = written
        if not torn:
            row.pop("missing", None)
        if key and key not in row["learned"]:
            row["learned"].append(key)
        self.table.buttons.save_advancement(project, saved)
        one["body"] = self.of(one)

    def records(self, one: dict, art: str, book: str) -> None:
        """An art of a Way that is not theirs. They have it exactly as the book gives it."""
        project = one["data"]["project"]
        saved = table_advance.normalized(self.table.buttons.get(project).get("advancement"))
        saved["manuals"].append({"id": f"story.{art}", "name": book, "talents": [art], "cl": one["body"]["level"]})
        self.table.buttons.save_advancement(project, saved)
        one["body"] = self.of(one)

    def first(self, one: dict, aspect: str) -> dict[str, list[dict]]:
        """The arts that a new Way begins with, each with what it leaves open of the Way."""
        have = table_advance.known(sheet := self._sheet(one["data"]["project"]))
        return self._firsts(aspect, self._open({**have, "aspects": {aspect}}), sheet)

    def opens(self, one: dict, aspect: str, art: str) -> None:
        """One more Way, with what it brings by itself and a first art. What it leaves open stands after the "=" of the art, or is as chance has it."""
        project, (art, _, form) = one["data"]["project"], art.partition("=")
        asks = feature_choices.acquisition_menu(self._sheet(project), aspect)
        # Winning the Way in the Story supplies the GM approval for a Restricted or Forbidden scripture (Handbook 7).
        granted = bool(dao.ACCESS[aspect].get("access_category")) and path_access.can_learn(aspect, map(_id, one["body"]["paths"]), one["body"]["arts"])
        self.table.add_advancement(project, "aspect", aspect, source="manual", gm=granted, feature_choices={
            row["feature_id"]: (form if "gift" not in feature_choices.contracts()[row["feature_id"]] else "")
            or mortal.chance.choice([form for form in row["options"] if art in feature_choices.begins(form["id"])] or [form for form in row["options"] if form["id"] != art])["id"] for row in asks})
        self.learn(one, art)

    def refuses(self, one: dict, method: str) -> str:
        """Why a body cannot go over to this Method, if it cannot. Another path is a thing of a second level or a later one."""
        if one["body"]["level"] < 2 and {*dao.methods()[method]["paths"]} - one["body"]["paths"].keys():
            return "Not before your second level: another path comes with it."
        return " ".join(table_method.status(self._sheet(one["data"]["project"]), table_method._source().methods[method])["reasons"])

    def turns(self, one: dict, method: str, book: str) -> None:
        """Another Method carries them from now on. A path that it teaches and they have never walked begins in them, on the ability that suits it best. What is left in the body stays, as far as it holds that much."""
        left, level = arts.left(one), one["body"]["level"]
        self.table.change_method(one["data"]["project"], {"method_id": method, "source": "scripture", "note": book, "opportunity": "scripture study", "completed": True, "save": True})
        for new in (_id(path) for path in dao.methods()[method]["paths"] if path not in one["body"]["paths"]):
            self._raise(one, level, {"second_path": [new], f"key:{new}": [max(key_options(new), key=one["body"]["scores"].get)]})
        one["body"] = self.of(one)
        one["data"]["spent"] = {pool: max(0, most - left.get(pool, most)) for pool, most in one["body"]["pools"].items()}

    def _climb(self, project: str, level: int, choices: dict[str, list[str]], dice: Dice | None = None) -> Climb:
        """The way up to this level, with every choice on it."""
        return Leveling(self.state.creation, story=True).walk(project, level, _choices(level, choices), NONE_MADE, dice)

    def _next(self, one: dict, path: str) -> tuple[int, dict[str, list[str]]]:
        """The next level of one path alone: the level that they stand at afterwards, which is that of their highest path, and what holds the others where they are."""
        walks = one["body"]["paths"]
        level = max(one["body"]["level"], walks[path]["level"] + 1)
        return level, {f"raise:{_id(each)}": [str(row["level"] + (each == path))] for each, row in walks.items()} if len(walks) > 1 else {}

    def ahead(self, one: dict, path: str) -> dict:
        """What the next level of a path brings by itself, and what it lets them choose."""
        project, (level, stands) = one["data"]["project"], self._next(one, path)
        walk, sheet = self._climb(project, level, stands), self._sheet(project)
        steps = {row["slot"].partition(":")[0]: row for row in walk.rows}
        rows = {kind: row["options"] for kind, row in steps.items()}
        study = [row for row in rows.get("study", ()) if row["id"] not in one["body"]["books"].values()]
        for book in one["body"]["written"].values():
            study.extend(dict(id=move["id"], name=move["name"], line=f"{manuals.made_of(move['id'], sheet)}. {move['says']}")
                         for move in book["techniques"] if move["cl"] <= level and move["id"] not in arts.held(one))
        grows, insight = [row["id"] for row in rows.get("rise", ())], walk.menus.insight_rise
        told = lambda key, asked, card="": [{"id": option["id"], "name": option["name"], "text": arts.choice(key, option["id"]) or arts.printed(card)} for row in asked for option in row["options"]]
        return {"arts": [arts.art(row["id"], *one["body"]["walks"]) | {"asks": told(row["id"], feature_choices.acquisition_menu(sheet, row["id"]))} for row in rows.get("talent", ())],
                "study": study, "study_limit": arts.PRACTISED if level > one["body"]["level"] else arts.spare(one),
                "many": steps["talent"]["needs"] if "talent" in steps else 0,
                "versions": _versions(rows.get("versions", [])),
                "schools": self._schools(one, walk, path, rows["subpath"]) if "subpath" in rows else [],
                "scores": [key[:3] for key in grows if key.endswith(":2")],
                "insights": [{"id": key, "name": walk.menus.names[key], "text": arts.plain(walk.menus.text(key)["text"]), "scores": insight(key)["allowed_abilities"]} for key in grows if ":" not in key and insight(key)],
                "forms": [{"id": key, "name": row["label"], "options": told(key, [row], feature_choices.contracts()[key].get("adds_to", key))} for row in walk.rows for kind, _, key in [row["slot"].partition(":")] if kind == "pick"],
                "raised": self._raised(one, walk, level) if "immortal" in steps else [],
                "foundations": self._foundations(one, rows["foundation"]) if "foundation" in rows else []}

    def _raised(self, one: dict, walk: Climb, level: int) -> list[dict]:
        """The Immortal Arts that this level lets them choose from, the same ones every time they look."""
        shop, dice = walk.workshop(), random.Random(f"{one['id']} {level}")
        return [own.raised(shop, design, one["body"]["walks"]) | {"design": design} for design in own.high(shop, dice, walk.have_made("immortal"))]

    def _foundations(self, one: dict, options: list[dict]) -> list[dict]:
        """The Foundations that would hold somebody with this path and scripture, those first that suit the Way that leads them. The forbidden ones never show themselves."""
        mine, order = dao.every()[dao.leads(one)]["record"], [row["id"] for row in options]
        suits = lambda key: mine in foundation_mechanics.verified_foundation_records()[key]["affinity_aspect_ids"]
        random.Random(one["id"]).shuffle(order)  # the same ones every time they look
        return [each for key in sorted(order, key=suits, reverse=True) if (each := _foundation(key))["grade"] != "Forbidden"]

    def forms(self, one: dict) -> list[dict]:
        """The same for somebody who has not come as far as that yet."""
        return self._foundations(one, next(row["options"] for row in self._climb(one["data"]["project"], forming.GATE, {}).rows if row["slot"] == "foundation"))

    def _schools(self, one: dict, walk: Climb, path: str, options: list[dict]) -> list[dict]:
        """The schools of a path that take in anybody, those first that suit the Way that leads them. The path of the spirit has none:
        its traditions come to somebody in ways of their own, and the story tells which."""
        kept, level = {row["canonical_id"]: row for row in walk.rules.authority.subpath_catalog(_id(path))["records"]}, one["body"]["paths"][path]["level"] + 1
        tier = min(row["access"]["tier"] for row in kept.values() if row["access"]["tier"] in ("open", "restricted"))
        suits = lambda row: dao.leads(one).removeprefix("Way of ").removeprefix("the ") in kept[row["id"]]["identity"].get("aspect_synergies", ())
        return [{"id": row["id"], "name": row["name"], "about": kept[row["id"]]["identity"]["primary_identity"], "comes": kept[row["id"]]["access"].get("access_description", ""),
                 "text": "\n\n".join(f"{each['display_name']}\n{arts.art(each['canonical_id'])['text']}" for each in level_features(walk.rules, [], [row["id"]], level))}
                for row in sorted(options, key=suits, reverse=True) if kept[row["id"]]["access"]["tier"] == tier]

    def rise(self, one: dict, path: str, learned: str, school: str = "", insight: str = "", score: str = "", foundation: str = "", versions: str = "", forms: str = "", raised: str = "", study: str = "") -> None:
        """The next level of a path, with what was chosen for it. What the Story has no question for is taken as it suits them."""
        high = [each["design"] for each in self.ahead(one, path)["raised"] if each["name"] == raised] if raised else []
        project, (level, stands), picked = one["data"]["project"], self._next(one, path), [art.partition("=") for art in learned.split()]
        plus = self.state.creation.rules().menus.insight_rise(insight)["amount"] if insight else 2
        written = {move["id"]: book["id"] for book in one["body"]["written"].values() for move in book["techniques"] if move["cl"] <= level}
        choices = {**stands, f"study:{level}": [key for key in study.split() if key in manuals.techniques()], "versions": versions.split(), f"talent:{level}": [art for art, _, _ in picked], **{f"pick:{row['feature_id']}": [which] for art, _, which in picked for row in feature_choices.acquisition_menu(self._sheet(project), art)},
                   **({f"subpath:{_id(path)}": [school]} if school else {}), **({"foundation": [foundation]} if foundation else {}), **{f"pick:{key}": [which] for key, _, which in (form.partition("=") for form in forms.split())},
                   **({f"rise:{level}": [insight], f"rise_ability:{level}": [f"{score}:{plus}"]} if insight else {f"rise:{level}": [f"{score}:{plus}"]} if score else {})}
        if versions or one["body"]["versions"]:
            rolled = self._climb(project, level, choices, Dice()).new()
            choices.update({slot: picks for slot, picks in rolled.items() if slot.startswith("gift:")})
        self._raise(one, level, choices, high)
        for key in study.split():  # each in the place of an art that practice could add
            if key in written:
                self.studies(one, written[key], key)
            arts.counts(one)

    def _raise(self, one: dict, level: int, choices: dict[str, list[str]], high: list[dict] | None = None) -> None:
        project = one["data"]["project"]
        Leveling(self.state.creation, story=True).rise(project, level, _choices(level, choices), NONE_MADE | ({"immortal": high} if high else {}))
        one["body"] = self.of(one)

    # Fighting

    def prepare_dungeon(self, plan: dict) -> None:
        from dungeons import tokens
        tokens.prepare(self.state, plan)

    def foe(self, person: dict, level: int) -> dict:
        """Somebody the player fights has a character of their own, and it grows up to the level they are to be fought at. A beast is as strong as it came."""
        own, pick = person["data"], mortal.chance.choice
        if build := frame(person):
            return {"project": "beast" in own and own.get("project") or self.state.combat.add_creature(build | {"name": person["name"]})}
        one = {**person, "data": {**own, "aspect": own["dao"]}}
        if "project" not in own:
            draft = own.get("draft") or self._newcomer(person, level)
            rules = self.state.creation.rules()
            with self.state.db.transaction(atomic=True):
                one["data"]["project"] = make(self.state, rules, draft)
            one["data"]["path"] = next(path for path in dao.PATHS if _id(path) == draft["choices"]["path"][0])
            if draft["level"] == level:
                self.state.character_library_archives.archive(one["data"]["project"])
                return {"project": one["data"]["project"], "path": one["data"]["path"], "version": next(iter(draft["choices"].get("versions", ())), "")}
        one["body"] = self.of(one)
        if one["body"]["level"] < level:
            forms = next((self._foundations(one, row["options"]) for row in self._climb(one["data"]["project"], level, {}).rows if row["slot"] == "foundation"), None)
            self._raise(one, level, self._climb(one["data"]["project"], level, {"foundation": [pick([form for form in forms if form["grade"] not in forming.GREAT][:4])["id"]]} if forms else {}, Dice()).new())
        self.state.character_library_archives.archive(one["data"]["project"])  # nobody plays them, so they are not on the list
        return {**{key: one["data"][key] for key in ("project", "path")}, "version": next((row["id"] for row in one["body"]["versions"]), "")}

    def outfit(self, world, person: dict) -> None:
        """Roll the same life once, when first seen or sent to fight. Only the board needs a finished project."""
        data, level = person["data"], mind.level(person)
        if not level or "project" in data or "draft" in data or "background" not in data or frame(person):
            return
        draft = self._newcomer(person, level, world)
        with world.saving():
            for item in treasures.rolled(draft, self.state.creation.rules().menus.treasures):
                treasures.lay(world, item, person["id"], person["region"])
            data["draft"] = draft
            world.change(person["id"], data=data)

    def _newcomer(self, person: dict, level: int, world=None) -> dict:
        """Their Dao and their past are given. The same dice choose their training and what suits their hand."""
        own, pick, rules = person["data"], mortal.chance.choice, self.state.creation.rules()
        name, path = own["dao"], own.get("path") or dao.walks(person)
        born = own["background"] if own["background"] != "Spirit" else pick(mortal.backgrounds())["name"]
        background = "tianxia.background." + mortal.slug(born)
        homes = [row["background_talent_choice_id"] for row in rules.menus.routes(background) if rules.menus.talents[row["canonical_talent_id"]]["minimum"] == 1]
        choices = {"versions": [version] if (version := dao.follows(person)) else [], "path": [_id(path)], "method": [pick(dao.suited(name, path))["id"]], "aspect": [dao.every()[name]["record"]],
                   "background": [background], "background_talent": [pick(homes)], "manuals": []}  # a book is found by play
        if level >= forming.GATE:
            forms = [key for key, row in foundation_mechanics.verified_foundation_records().items() if row["grade"] not in (*forming.GREAT, "Forbidden") and table_foundation.status(row, choices["path"])["legal"]]
            choices["foundation"] = [pick(forms)]
        band = power(person, world)
        if band != "rival/boss" and re.search(r"\b(soldier|watchman|trooper)\b", person["about"], re.I):
            choices.update(dict.fromkeys(("treasure_weapon", "treasure_armor", "wondrous", "consumables"), []))
        draft = {"name": person["name"], "idea": name, "level": level, "power": band, "choices": choices}
        return draft | {"choices": Walk(rules, rules.menus, draft, Dice()).choices}

    def actor(self, one: dict) -> str:
        return arena.actor(one)

    def match(self, sides: list[list[dict]], ground: dict, how: dict) -> str:
        """Both sides on the board, for the player to fight there."""
        return arena.begin(self.state.combat, sides, ground, how, True)

    def over(self, match: str) -> bool:
        return arena.over(self.state.combat, match)

    def there(self, match: str) -> bool:
        """Whether a fight on the board still stands among the saved fights."""
        return self.state.combat._match_dir(match).is_dir()

    def by_hand(self, match: str) -> set[str]:
        """Whom of those on the board (``actor``) a player still plays."""
        return arena.by_hand(self.state.combat, match)

    def plays(self, match: str, hands: list[dict]) -> bool:
        """The game plays these characters on the board from now on. Whether the fight is over then: it stops wherever another player is to move.
        What the board itself runs its turns with does it, since only one at a time can move a fight on."""
        table, seats = self.state.fight_router, self.state.agent_seats
        if not self.over(match):
            for each in map(self.actor, hands):
                table.ask(match, "seat", lambda: seats.set_seat(match, each, "AI"), {"actor_id": each, "control": "AI"})
            runs = table.ask(match, "automatic-run", lambda: seats.start(match, to_end=True), {"to_end": True})
            while runs["running"]:
                time.sleep(0.2)
                runs = table.ask(match, "seat-status", lambda: seats.status(match))
            if runs["status"] == "ERROR":
                raise ValueError("the fight stopped in the middle. Send it again.")
        return self.over(match)

    def fought(self, sides: list[list[dict]], match: str) -> dict:
        """How a fight on the board went."""
        return arena.went(self.state.combat, self.table, sides, match)

    def fight(self, sides: list[list[dict]], ground: dict, how: dict) -> Future:
        """A fight that nobody plays by hand."""
        return self.arena.fight(sides, ground, how)
