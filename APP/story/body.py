"""The body of whoever has awakened: a character of the game's own, the same one that fights on the board.

Whatever the rules say about them is read from their character sheet. The Story keeps only what happens to them from day to day:
the wounds, the spent qi, the attainment, the days of practice. A mortal has no such sheet yet; ``mortal.body`` is theirs.
"""
from __future__ import annotations

from functools import lru_cache
import json
import random
import re

from combat import table_advance, table_foundation, table_levelup
from combat.gate5_service import FACTORY_ACTOR_PREFIX
from factory_authoring import path_access
from factory_authoring.owner_items import OwnerItemStore
from non_aspect_authority import foundation_mechanics
from path_keys import sheet_key
from . import arts, dao, fight, mortal, standing


GREAT = ("Legendary", "Mythic")


@lru_cache(maxsize=None)
def _foundation(key: str) -> dict:
    """A Foundation in the Bible's words: what it is, what it says of itself, and what it does from the start."""
    record = foundation_mechanics.verified_foundation_records()[key]
    text = foundation_mechanics.foundation_bible_section(record).text
    return {"id": key, "name": record["display_name"], "grade": record["grade"], "about": arts.plain(foundation_mechanics.foundation_summary(record)), "saying": next(iter(re.findall(r"^> \*(.+)\*$", text, re.M)), ""),
            "does": [{"name": each["name"], "text": arts.plain(each["text"]), "about": arts.short(arts.plain(each["text"]), each["name"])} for each in foundation_mechanics.foundation_bible_features(record) if each["stage"] == "Awakened"]}


class Bodies:
    def __init__(self, state, tabletop):
        self.state, self.table, self.owned = state, tabletop, OwnerItemStore(tabletop.combat.userdata_root / "owner_items")

    def _sheet(self, project: str) -> dict:
        return self.state.combat._factory_owner_sheet(project)

    def of(self, one: dict) -> dict:
        """What this player's character is and can do."""
        if "project" not in one["data"]:
            return mortal.body(one["data"])
        sheet = self._sheet(one["data"]["project"])
        have, stats, held = table_advance.known(sheet), sheet["ability_scores_and_statistics"], sheet["aspects_and_talents"]
        learned = [held["background_talent_record_id"], *held["learned_talent_record_ids"]]
        return {"level": have["cl"], "pb": have["pb"], "hp": stats["hit_points"]["maximum"], "die": 12 if one["data"]["path"] == "Body Refining" else 8,
                "pool": stats["primary_resource"]["name"], "most": stats["primary_resource"]["maximum"], "key": sheet_key(sheet), "scores": table_advance.current_scores(sheet),
                "skills": {row["skill"]: row["bonus"] for row in stats["skills"]}, "method": sheet["method"]["display_name"], "learned": len(learned),
                "arts": [*sheet["path_and_subpath"]["path_feature_record_ids"], *held["automatic_aspect_component_record_ids"], *learned],
                "insights": [(row["name"], row["text"]) for row in table_advance.normalized(self.table.buttons.get(one["data"]["project"]).get("advancement"))["insights"]],
                "open": self._open(have), "spare": self._spare(have), "foundation": _foundation(sheet["foundation"]["foundation_id"]) if table_foundation.possessed(sheet) else None}

    def _open(self, have: dict) -> list[str]:
        """The arts that somebody who has all this can learn now."""
        return [row["canonical_talent_id"] for row in self.table._catalog_talents()
                if row.get("owning_canonical_aspect_id") in have["aspects"] and row["canonical_talent_id"] not in have["talents"]
                and not row.get("automatic_grant") and not row.get("background_only") and table_advance.talent_status(row, have)["legal"]
                and not path_access.blocked(row["canonical_talent_id"], have["paths"], owned_ids=have["talents"])]

    def _spare(self, have: dict) -> int:
        """How many arts are left once every level still to come has taken its own. Some Aspects have very few."""
        got, left = set(have["talents"]), [arts.PRACTISED]
        for level in range(have["cl"] + 1, standing.TOP + 1):
            while new := self._open({**have, "cl": level, "talents": got}):
                got.update(new)
            left.append(len(got) - len(have["talents"]) - (level - have["cl"]))
        return min(left)

    # Waking

    def offer(self, background: str, ways: list[str]) -> dict:
        """What there is to choose when somebody of this background wakes: an art of their home, with its Aspect, and on each path of a
        way the first arts of its Aspect, with those homes that leave enough arts to grow on: two at the waking, and one for every level."""
        homes = self.state.creation.rules().menus.routes("tianxia.background." + mortal.slug(background))
        new = lambda aspects, *arts, path=None: {"cl": 1, "pb": 2, "paths": ["tianxia.path." + mortal.slug(path)] if path else [], "path_id": None, "aspects": set(aspects), "talents": set(arts), "forged": []}
        rows = {row["canonical_talent_id"]: row for row in self.table._catalog_talents()}
        homes = [{"id": one["background_talent_choice_id"], "name": one["background_talent_display_name"], "way": self.table._aspect_names()[one["canonical_aspect_id"]], "aspect": one["canonical_aspect_id"], "art": one["canonical_talent_id"],
                  "arts": {path: self._open(new([one["canonical_aspect_id"]], path=path)) for path in dao.PATHS}} for one in homes
                 if table_advance.talent_status(rows[one["canonical_talent_id"]], new([one["canonical_aspect_id"]]))["legal"]]  # one of them needs a higher level
        grown = lambda way, path: [home["id"] for home in homes if self._spare(new([dao.aspects()[way]["record"], home["aspect"]], home["art"], path=path)) >= 2]
        return {"homes": homes, "ways": {way: {path: {"arts": self._open(new([dao.aspects()[way]["record"]], path=path)), "homes": left} for path in dao.aspects()[way]["paths"] if (left := grown(way, path))} for way in ways}}

    def build(self, one: dict, home: str, method: str, learned: list[str], kit: str, picks: dict) -> str:
        """Make the character of somebody who awakens, out of everything the player chose. The dice take what the Story has no question for."""
        data, path, insight = one["data"], "tianxia.path." + mortal.slug(one["data"]["path"]), "tianxia.origin_insight." + mortal.slug(one["data"]["insight"]["name"])
        raised, first, second = mortal.raised_by(data), *learned
        return self._make(one["name"], data["aspect"], 1, {
            "path": [path], f"key:{path}": [mortal.key(data)], "method": [method], "aspect": [dao.aspects()[data["aspect"]]["record"]], "aspect_talent": [first], "talent:1": [second],
            "background": ["tianxia.background." + mortal.slug(data["background"])], "background_talent": [home], "background_ability": [f"{raised}:2"], "origin": [insight], "origin_skill": self._born_with(insight, data),
            "scores": [f"{key}:{score - 2 * (key == raised)}" for key, score in data["abilities"].items()], "kit": [kit], **{f"kit:{choice}": [str(pick)] for choice, pick in picks.items()}})

    def _make(self, name: str, concept: str, level: int, choices: dict[str, list[str]]) -> str:
        """A finished character of the game's own. In the Story nobody starts with more arts than their levels give, or with treasures."""
        none = [*(f"training:{number}" for number in range(1, level + 1)), "forged", "treasure_weapon", "treasure_armor", "wondrous", "consumables", "bought"]
        return self.state.creation.make({"name": name, "idea": concept, "level": level, "power": "heroic", "choices": {**dict.fromkeys(none, []), **choices}})

    def _born_with(self, insight: str, data: dict) -> list[str]:
        """What their Origin Insight trained them in, which is the last thing a birth writes down. Where the Bible leaves it open
        ("one Service Trade") the birth has made it into something of its own, and the sheet keeps the Bible's word for it."""
        return [name for name in self.state.creation.rules().menus.origin_skills(insight) if name.casefold() == data["trained"][-1].casefold()]

    def _settle(self, project: str) -> None:
        """What a path leaves open is settled by the ability it rests on."""
        sheet = self._sheet(project)
        if owed := table_levelup.pending_feature_choices(sheet):
            rests = sheet_key(sheet).lower()
            self.table.set_feature_picks(project, {row["feature_id"]: next((option["id"] for option in row["options"] if option["id"] == rests), row["options"][0]["id"]) for row in owed})

    def end(self, one: dict) -> None:
        """Their character goes too: out of sight now, and for good when the game starts the next time."""
        if project := one["data"].get("project"):
            self.state.character_library_archives.archive(project)
            self.state.project_deletion_queue.request(project, requested_by="story", confirmation=project)

    def bears(self, one: dict, treasures: list[dict]) -> None:
        """The treasures that they carry are on their sheet, with as much of a pill or a charm as there is, and those they no longer have are off it."""
        project, on = one["data"]["project"], one["data"].setdefault("bears", {})
        has = {f"{item['id']} {item['data'].get('uses', '')}".strip(): item["data"] for item in treasures}
        for item in on.keys() - has.keys():
            self.owned.remove(project, on.pop(item))
        for item in has.keys() - on.keys():
            on[item] = self.owned.give(project, has[item]["treasure"], pieces=has[item].get("uses"))["item_uid"]

    # Growing

    def learn(self, one: dict, art: str) -> None:
        self.table.add_advancement(one["data"]["project"], "talent", art)
        one["body"] = self.of(one)

    def _menu(self, project: str) -> dict:
        saved = table_advance.normalized(self.table.buttons.get(project).get("advancement"))
        return table_levelup.menu(self._sheet(project), self.table._catalog_talents(), saved, self.table._catalog_insights())

    def ahead(self, one: dict) -> dict:
        """What the next level brings by itself, and what it lets them choose."""
        menu, have = self._menu(one["data"]["project"]), table_advance.known(self._sheet(one["data"]["project"]))
        able = lambda rows: [row for row in rows if row["legal"]]
        return {"arts": [arts.art(row["id"]) for row in able(menu["talents"]) if not path_access.blocked(row["id"], have["paths"], owned_ids=have["talents"])],
                "schools": [row for group in menu["subpaths"] for row in self._schools(one, group)],
                "scores": [key for key, score in menu["scores"].items() if score <= menu["ability_rule"]["cap"] - 2] if menu["advancement_choice"] else [],
                "insights": [{"id": row["id"], "name": row["name"], "text": arts.plain(row["summary"]), "scores": row["ability_rule"]["allowed_abilities"]}
                             for row in able(menu["insights"]) if row["ability_rule"] and not row["choice_options"]],
                "foundations": self._foundations(one, menu["foundation"]) if menu["foundation"] else []}

    def _foundations(self, one: dict, menu: dict) -> list[dict]:
        """Four Foundations that would hold somebody with this path and scripture, those first that suit their Aspects.
        A great one shows itself only to whom Heaven's storm could not shake, and the forbidden ones never do."""
        mine, order = dao.aspects()[one["data"]["aspect"]]["record"], [row["id"] for row in menu["options"] if row["legal"]]
        suits = lambda key: mine in foundation_mechanics.verified_foundation_records()[key]["compatibility_traits"]["affinity_aspect_ids"]
        random.Random(one["id"]).shuffle(order)  # the same ones every time they look
        every = [_foundation(key) for key in sorted(order, key=suits, reverse=True)]
        great = [each for each in every if each["grade"] in GREAT and one["data"].get("open") == 0][:1]
        return [*great, *(each for each in every if each["grade"] not in (*GREAT, "Forbidden"))][:4]

    def _schools(self, one: dict, group: dict) -> list[dict]:
        """The schools of a path that take in anybody, those first that suit the Aspect. The path of the spirit has none:
        its traditions come to somebody in ways of their own, and the story tells which."""
        kept = {row["canonical_id"]: row for row in table_levelup.source().subpath_catalog(group["path_id"])["records"]}
        tier = min(row["access"]["tier"] for row in kept.values() if row["access"]["tier"] in ("open", "restricted"))
        suits = lambda row: one["data"]["aspect"].removeprefix("Way of ").removeprefix("the ") in kept[row["id"]]["identity"].get("aspect_synergies", ())
        return [{"id": row["id"], "name": row["name"], "about": kept[row["id"]]["identity"]["primary_identity"], "comes": kept[row["id"]]["access"].get("access_description", ""),
                 "text": "\n\n".join(f"{each['name']}\n{arts.art(each['id'])['text']}" for each in row["feature_rows"])}
                for row in sorted(group["options"], key=suits, reverse=True) if row["legal"] and kept[row["id"]]["access"]["tier"] == tier and not row["build_choices"]]

    def rise(self, one: dict, art: str, school: str = "", insight: str = "", score: str = "", form: str = "") -> None:
        """The next level, with what was chosen for it."""
        project = one["data"]["project"]
        menu = self._menu(project)
        grown = {"advancement": "insight", "insight_id": insight, "insight_ability": score} if insight else {"advancement": "ability", "changes": {score: 2}} if score else {}
        if form:
            stages = next(row["stage_options"] for row in menu["foundation"]["options"] if row["id"] == form)
            grown |= {"foundation_id": form, "foundation_initial_stage": "Awakened" if "Awakened" in stages else stages[0]}
        self.table.level_up(project, {"cl": menu["cl"], "talent_ids": [art], "subpaths": {group["path_id"]: school for group in menu["subpaths"]}, "access_confirmed": True,
                                      "feature_choices": {row["feature_id"]: row["options"][0]["id"] for row in menu["feature_choices"]}, **grown})
        self._settle(project)
        one["body"] = self.of(one)

    # Fighting

    def foe(self, person: dict, level: int) -> dict:
        """Somebody the player fights has a character of their own, and it grows up to the level they are to be fought at."""
        own, pick = person["data"], mortal.chance.choice
        one = {**person, "data": {**own, "aspect": own["dao"]}} if "project" in own else self._newcomer(person, min(level, 4))
        one["body"] = self.of(one)
        while one["body"]["level"] < level:
            ahead, key = self.ahead(one), one["body"]["key"]
            scores = ahead["scores"]
            self.rise(one, pick(ahead["arts"])["key"], pick(ahead["schools"][:4])["id"] if ahead["schools"] else "", "", key if key in scores else pick(scores) if scores else "", pick(ahead["foundations"])["id"] if ahead["foundations"] else "")
        self.state.character_library_archives.archive(one["data"]["project"])  # nobody plays them, so they are not on the list
        return {key: one["data"][key] for key in ("project", "path")}

    def _newcomer(self, person: dict, level: int) -> dict:
        """Their Dao and their past are given, and the dice choose the rest."""
        own, pick = person["data"], mortal.chance.choice
        name, past = own["dao"], own["background"] if own["background"] != "Spirit" else None
        while not (paths := self.offer((born := past or pick(mortal.backgrounds())["name"]), [name])["ways"][name]):
            name, past = name if past else pick(list(dao.aspects())), None  # too few arts for their Aspect: another past, then another Aspect
        path = pick(list(paths))
        project = self._make(person["name"], name, level, {"path": ["tianxia.path." + mortal.slug(path)], "method": [pick(dao.suited(name, path))["id"]], "aspect": [dao.aspects()[name]["record"]],
                                                           "background": ["tianxia.background." + mortal.slug(born)], "background_talent": [pick(paths[path]["homes"])]})
        return {**person, "data": {**own, "path": path, "aspect": name, "project": project}}

    def actor(self, one: dict) -> str:
        return FACTORY_ACTOR_PREFIX + one["data"]["project"]

    def grounds(self) -> dict[str, str]:
        """The battle maps, each with what one sees there."""
        return {row["arena_id"]: f"{row['display_name']}. {row['description'].partition('. ')[0]}." for row in self.state.combat.tabletop_maps.list() if row.get("description")}

    def match(self, one: dict, foe: dict, ground: str | None, by_hand: bool) -> str:
        """The two of them on the board, the player's character as hurt and as spent as they are."""
        return self.state.combat.create_factory_match(
            project_ids=[one["data"]["project"]], opponent_actor_ids=[self.actor(foe)], arena_id=ground, display_name=f"{one['name']} and {foe['name']}",
            starts={self.actor(one): {"current_hp": mortal.hp(one), "cp": arts.left(one)}}, control_modes={self.actor(one): "MANUAL" if by_hand else "LOCAL_AUTO"})["match_id"]

    def over(self, match: str) -> bool:
        """From what the board writes down after every step. To load the fight would hold up whoever is playing it."""
        return json.loads((self.state.combat._match_dir(match) / "Manifest.json").read_text(encoding="utf-8")).get("terminal_result") is not None

    def fought(self, one: dict, match: str) -> dict:
        """Have the game play what is left of a fight, and say how it went."""
        combat, me = self.state.combat, self.actor(one)
        if not self.over(match):
            combat.set_controller_mode(match, actor_id=me, controller_mode="LOCAL_AUTO")
        while not self.over(match):
            self.table.auto_step(match, 10**9)
        end = combat.final_summary(match)
        (mine, theirs), won = sorted((row for row in end["actors"] if row["primary_combatant"]), key=lambda row: row["entity_id"] != me), end["terminal_result"].get("winning_team_id")
        pieces = lambda who: {key.removeprefix("resource:item."): left for key, left in who["resources_remaining"].items() if key.startswith("resource:item.")}
        return {"won": won and won == mine["team_id"], "rounds": end["rounds"], "hp": mine["final_hp"]["current"], "left": mine["resources_remaining"].get("resource:core." + one["body"]["pool"].lower(), 0),
                "pieces": [pieces(mine), pieces(theirs)], "story": fight.story(self.table.events(match, 0)["events"])}

