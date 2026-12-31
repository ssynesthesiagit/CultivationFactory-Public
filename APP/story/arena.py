"""Fights that nobody plays by hand.

Each has a process of its own and a folder in memory that is gone with it: several are fought at once, on as many cores, nothing waits
for a disk, and the game goes on beside them. The server's fork server has the rules loaded already (app/fight_preload.py).
"""
from __future__ import annotations

from concurrent.futures import Future, ProcessPoolExecutor
import json
from multiprocessing import get_context
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from combat.computer_players import HEART, HIGHEST, TACTICS, effort
from combat.factory_compiler import USES, is_per_target, printed_limit
from combat.fight_rules import start
from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService, CombatServiceError
from combat.land import make_map
from combat.tabletop import MAP_PREFIX, to_battlefield
from combat.tabletop_service import TabletopService
from . import arts, fight, mortal

MEMORY = "/dev/shm"
READS = ("character_sheets", "tabletop_buttons", "owner_items")  # what the board knows of its fighters
AT_ONCE = 4
TEAMS = ("team:factory", "team:opponents")  # what the board calls the two sides
HIT_DICE = "resource:named.hit_dice"  # the pool that whoever has a Core pays some of its gifts from; nobody else has it


def actor(one: dict) -> str:
    return FACTORY_ACTOR_PREFIX + one["data"]["project"]


def skill(one: dict) -> int:
    """How well the computer plays them: a player's character and whoever rules as well as it can, everybody else by their own effort, which is theirs for good, and no worse than their realm has taught them."""
    return HIGHEST if one["kind"] == "player" or "rules" in one["data"] else max(effort(actor(one)), min(HIGHEST, 1 + mortal.realm(fight.level(one))))


def over(combat: CombatService, match: str) -> bool:
    """From what the board writes down after every step. To load the fight would hold up whoever is playing it."""
    return json.loads((combat._match_dir(match) / "Manifest.json").read_text(encoding="utf-8")).get("terminal_result") is not None


def begin(combat: CombatService, sides: list[list[dict]], ground: dict, how: dict, by_hand: bool = False) -> str:
    """Both sides on the board, and whoever stands by, a player's character as hurt and as spent as they are. ``how``: whoever is "caught" is surprised, whoever is "hurt" has no more hit points than that, "turns" says who changes sides on the way (fight.torn), and "light" how the story calls the light (fight.LIGHTS), if it is not that of the hour.
    "uses" is what everybody has left of the powers that a rest has not brought back yet. The fight keeps the map, which is on no list of maps."""
    ours, foes, *aside = sides
    everybody = {one["id"]: one for one in sum(sides, [])}
    played = [one for one in everybody.values() if one["kind"] == "player"]
    starts = {actor(one): {"current_hp": mortal.hp(one), "cp": {f"resource:core.{pool.lower()}": now for pool, now in arts.left(one).items()} | {HIT_DICE: one["body"]["level"] - one["data"].get("dice", 0)}} for one in played}
    starts |= {actor(everybody[int(who)]): {"current_hp": stands} for who, stands in how.get("hurt", {}).items()}
    for one in everybody.values():
        if used := how.get("uses", {}).get(one["id"]):
            starts.setdefault(actor(one), {}).setdefault("cp", {}).update(used)
    maps = combat.tabletop_maps
    light, lamps = fight.LIGHTS.get(how.get("light"), (None, {}))
    board = make_map(ground["plan"] | lamps, ground["seed"])
    land = None
    if "dungeon_style" in ground["plan"]:
        field = to_battlefield(board)
        field["tabletop"]["dungeon_tokens"] = {actor(one): one["data"]["dungeon_token"]
                                                for one in everybody.values() if "dungeon_token" in one["data"]}
        site = {"battlefield": field}
    else:
        land = maps.save(board)["map_id"]
        site = {"arena_id": MAP_PREFIX + land}
    try:
        match = start(combat, fight_rules=how.get("fight_rules", []),
            project_ids=[one["data"]["project"] for one in ours], opponent_actor_ids=[actor(one) for one in foes], neutral_actor_ids=[actor(one) for one in sum(aside, [])], **site, light=light, display_name=f"{ours[0]['name']} and {foes[0]['name']}",
            starts=starts, control_modes={actor(one): "MANUAL" for one in played if by_hand}, surprised=[actor(everybody[each]) for each in how.get("caught", ())],
            turns={actor(everybody[int(who)]): {"team": TEAMS[to], "when": actor(everybody[whom])} for who, (to, whom) in how.get("turns", {}).items()}, computer_skill={actor(one): skill(one) for one in everybody.values()},
            more_fights=True, computer_players={actor(one): TACTICS if one["data"].get("crowd") else HEART for one in everybody.values()})["match_id"]
    finally:
        if land:
            maps.delete(land)
    combat.controller.canon(match, {one["data"]["project"]: one["data"].get("pages", []) for one in everybody.values()})
    return match


def by_hand(combat: CombatService, match: str) -> set[str]:
    """Whom of those on the board a player plays."""
    return {one for one, mode in json.loads(combat._metadata_path(match).read_text(encoding="utf-8"))["participant_control_modes"].items() if mode == "MANUAL"}


def uses(engine, who: str) -> dict[str, list]:
    """The powers with a limit that somebody has used: how often they still have it, what brings it back, and its name. What comes back with the end of the fight is not among them."""
    body, out = engine.state.actors[who], {}
    for pool, left in body.resources.items():
        if pool.startswith(USES) and left < body.resource_maximums[pool] and not is_per_target(body, pool):
            by = [(each.display_name, (each.parameters.get("typed") or {}).get("use_limit")) for each in engine.action_catalog.values() if pool in dict(each.costs)]
            by += [(each["name"], each.get("use_limit")) for each in engine.typed_reaction_rows.get(who, []) if any(cost["resource_id"] == pool for cost in each.get("costs") or ())]
            name, limit = min(by, key=lambda each: len(each[0]), default=("", None))
            limit = str(limit or printed_limit("tianxia." + pool.partition("tianxia.")[2]))
            if back := next((each for each in mortal.BACK if each in limit.lower().replace("_", " ")), ""):
                out[pool] = [left, back, name or re.split("[.#]", pool)[-1].replace("_s_", "'s ").replace("_", " ").title().replace("'S ", "'s ")]
    return out


def went(combat: CombatService, table: TabletopService, sides: list[list[dict]], match: str) -> dict:
    """How a fight that is over went."""
    everybody = sum(sides, [])
    end, engine = combat.final_summary(match), combat._load_session(match).engine
    pages = combat.controller.remember(engine)
    rows, winner = {row["entity_id"]: row for row in end["actors"]}, end["terminal_result"].get("winning_team_id")
    up = {rows[actor(one)]["team_id"] for one in everybody if rows[actor(one)]["final_hp"]["current"] > 0} & {*TEAMS}
    if not winner and len(up) == 1:  # the last of the others has come over to them
        (winner,) = up

    def left(one: dict) -> dict:
        row = rows[actor(one)]
        has = {key.removeprefix("resource:"): number for key, number in row["resources_remaining"].items()}
        return {"on": TEAMS.index(row["team_id"]) if row["team_id"] in TEAMS else None, "hp": row["final_hp"]["current"], "full": row["final_hp"]["maximum"], "left": {pool: has.get(f"core.{pool.lower()}", 0) for pool in one["body"]["pools"]} if "body" in one else {}, "dice": row["resources_remaining"].get(HIT_DICE), "uses": uses(engine, actor(one)), "pieces": {key.removeprefix("item."): number for key, number in has.items() if key.startswith("item.")}, "page": pages[one["data"]["project"]]}

    return {"won": TEAMS.index(winner) if winner else None, "rounds": end["rounds"], "reason": end["terminal_result"].get("reason", ""),
            "each": {one["id"]: left(one) for one in everybody}, "story": fight.story(table.events(match, 0)["events"])}


def _alone(root: Path, data: Path, sides: list[list[dict]], ground: dict, how: dict) -> dict:
    os.nice(10)  # whoever plays on the board goes first
    with TemporaryDirectory(prefix="story-", dir=MEMORY) as folder:
        for name in READS:
            (Path(folder) / name).symlink_to(data / name)
        combat = CombatService(root, Path(folder))
        try:
            match = begin(combat, sides, ground, how)
            while not over(combat, match):
                combat.local_step(match, include_match=False)
            return went(combat, TabletopService(combat, Path(folder)), sides, match)
        except CombatServiceError as error:  # this class cannot be sent from one process to another, and the attempt would end the whole pool
            raise RuntimeError(str(error)) from error


class Arena:
    def __init__(self, combat: CombatService) -> None:
        self.folders = combat.source_root, combat.userdata_root
        self.pool = ProcessPoolExecutor(AT_ONCE, mp_context=get_context("forkserver"), max_tasks_per_child=1)

    def fight(self, sides: list[list[dict]], ground: dict, how: dict) -> Future:
        return self.pool.submit(_alone, *self.folders, sides, ground, how)
