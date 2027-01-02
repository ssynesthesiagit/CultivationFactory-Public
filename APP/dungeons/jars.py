"""Gu that outlive their bearer. The keepers of a party jar them, and win them over one night at a time."""
from collections import Counter

from combat.living_sources import PATH, awake_rows, rules_for
from combat.spiritual_bodies import BODIES
from creation import gu
from story import arena, mortal

from .bag import listed


def _keepers(run):
    return [hero for hero in run["party"] if PATH in hero["body"]["paths"]]


def catch(run, engine, dice):
    """Every second Gu in the fallen lives. A keeper has as many jars along as their PB, and the strongest Gu go in first."""
    have = run["bag"].get("jars", [])
    alive = [row["kind"] for actor in engine.state.actors.values() if actor.team_id != arena.TEAMS[0] and actor.current_hp <= 0
             for row in rules_for(engine, actor).get("stock", {}).values()
             if (kind := gu.KINDS.get(row["kind"])) and not (kind.get("unique") or dice.randrange(2))]
    room = sum(hero["body"]["pb"] for hero in _keepers(run))
    run["bag"]["jars"] = sorted(have + alive, key=lambda kind: -gu.KINDS[kind]["rank"])[:room]
    return list((Counter(run["bag"]["jars"]) - Counter(have)).elements())


def names(kinds):
    return listed([f"{gu.KINDS[kind]['name']} (rank {gu.KINDS[kind]['rank']})" for kind in kinds])


def night(state, run):
    """Each keeper sits down with one of them. What came of it, without those that want another night."""
    jars, said = run["bag"].get("jars", []), []
    for hero in _keepers(run)[:len(jars)]:
        kind, being = jars.pop(0), state.combat._factory_owner_sheet(hero["id"]).get("being", {})
        row, kin = gu.KINDS[kind], BODIES.get(being.get("spiritual_body"), {}).get("kin")
        roll = mortal.check(hero, "Cultivation", gu.will(row["rank"]))
        if roll["passed"] or row["family"] == kin:
            state.agent_seats.table.give_gu(hero["id"], {"do": "add", "ids": [kind]})
            said.append(f"{hero['name']} wins over {row['name']}.")
        elif roll["total"] <= roll["dc"] - 10:
            said.append(f"{row['name']} bites {hero['name']} and is gone.")
        else:
            jars.append(kind)
    return said


def home(state, run):
    """There is time enough there: night after night until each is won over or gone."""
    said = []
    while run["bag"].get("jars"):
        said += night(state, run)
    return said


def lotus(state, run, rest):
    """A lotus that is awake fills its keeper's Nectar again: the greatest after every fight, the others in a short rest, once or twice a day."""
    said = []
    for hero in _keepers(run):
        sheet, data = state.combat._factory_owner_sheet(hero["id"]), hero["data"]
        awake = [gu.KINDS.get(sheet["gu"][i]["kind"], {}) for i, up in awake_rows(sheet, gu.level_of(sheet), gu.KINDS).items() if up]
        grown = next((kind for kind in awake if kind.get("refills") == "scene"), None)
        if rest and not grown:
            daily = [kind for kind in awake for _ in range(kind.get("refills", 0))]
            grown = next(iter(daily[data.get("lotus", 0):]), None)
        if grown and data.get("spent", {}).pop("Nectar", 0):
            data["lotus"] = data.get("lotus", 0) + rest
            said.append(f"{grown['name']} fills {hero['name']} with Nectar again.")
    return " ".join(said)
