"""The realms above the Foundation: what forms in somebody there after Heaven's storm, and what people make of them.

Up to the Immortal Realm every path has a form of its own. Above it the form is the Way that leads them (dao.leads), whichever that is by now, and
what it does in each of those realms stands in the Bible. The words for all of it are in heights.md.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

from . import arts, dao, mortal

MASK = re.compile(r"\b(mortal|weaker|lesser|lower|ordinary|harmless|commoner|disguis\w*|pass for|hide|conceal\w*|suppress\w*|veil|mask|reveal\w*|show|unleash)\b", re.I)
MANNER = """Does this cultivator change how strong they appear? MORTAL if they pass for a mortal or hide all their cultivation. WEAKER if they pass for a lesser cultivator. SHOW if they let their real strength be seen. NO if they only speak of it or do something else, including hiding their face or belongings."""
PEER = "PEER | name of whoever looked closely to see how strong the character really is (once for that person), or shown if the character openly revealed their strength"
NUMBERS = ("Damage", "Radius", "Immunity")  # what is there for the fight board

@lru_cache(maxsize=1)
def realms() -> dict[str, dict[str, str]]:
    """What stands there on each realm."""
    _, *parts = Path(__file__).with_name("heights.md").read_text(encoding="utf-8").split("\n## ")
    return {title: dict(row.split(": ", 1) for row in rows.strip().splitlines()) for title, _, rows in (part.partition("\n") for part in parts)}


@lru_cache(maxsize=None)
def _given(way: str) -> dict[int, dict]:
    """What a Way is in whoever it leads, by the level at which that begins, as the Bible prints it: the name of the gift, what the player reads and what the game master is told."""
    text = (dao.ASPECTS / dao.every()[way]["file"]).read_text(encoding="utf-8").partition("## Mythic Realms")[2]
    rows = [(int(level), name, arts.plain(does).split(" | ")) for level, name, does in re.findall(r"^- \*\*[^*(]+\(CL (\d+)[^)]*\) — ([^:*]+):\*\* (.+)$", text, re.M)]
    return {level: {"name": name, "text": "\n".join(does), "about": arts.short("\n".join(line.rstrip(".") + "." for line in does if not line.startswith(NUMBERS)), name)} for level, name, does in rows}


def gifts(one: dict) -> list[dict]:
    """What the Way that leads them is in them by now. It is always there, and costs nothing."""
    level = one["body"]["level"]
    return [gift for least, gift in _given(dao.leads(one)).items() if least <= level] if level > mortal.BEGIN[4] else []


def form(one: dict, path: str, level: int) -> dict:
    """What takes form in them with this level of a path, the first of a realm."""
    realm = mortal.REALMS[mortal.realm(level)]
    row = realms()[realm]
    return {"realm": realm, "is": row.get("All") or row[path], "gift": level > mortal.BEGIN[4] and _given(dao.leads(one))[level]}


def told(one: dict, path: str) -> str:
    """The same for the game master, once they stand there."""
    new = form(one, path, one["body"]["level"])
    return f"{new['is']} {f'It is called {new["gift"]["name"]}, and it is always there: {new["gift"]["about"]}' if new['gift'] else ''} What people make of somebody in the {new['realm']}: {seen(one['body']['level'])}"


def sheet(one: dict) -> list[str]:
    """What the game master has to know."""
    return [f"What the {dao.leads(one)} is in them, always and at no cost: " + " ".join(f"{gift['name']}: {gift['about']}" for gift in own)] if (own := gifts(one)) else []


def meeting(player, name, level):
    """The difference people can actually see, including a disguise they saw through."""
    data, ours = player["data"], player["body"]["level"]
    shown = ours if data.get("peered", {}).get(name) else data.get("seems", ours)
    if shown == level:
        return ""
    high, low = max(shown, level), min(shown, level)
    above = player["name"] if shown > level else name
    gap = mortal.realm(high) - mortal.realm(low)
    manner = ("others scarcely dare look up" if gap > 1 else "voices drop, the proud bow, the merchant opens the back room" if gap else
              "even a group of beginners makes way" if high - low >= 2 else "a junior lets them speak first and a rival notices")
    return f" {above} is stronger here. Show this in conduct: {manner}. No numbers in speech."


def met(one: dict) -> str:
    """The end of the order to write. It stands there and not on the sheet, or what was said to them last week weighs more."""
    level = one["body"]["level"]
    if "seems" in one["data"]:
        mask = "a mortal" if not one["data"]["seems"] else "a weaker cultivator"
        saw = [name for name, knows in one["data"]["peered"].items() if knows]
        return f" Treat {one['name']} as {mask} until they show themselves. Only a close look from a higher realm can tell; leave that to the dice." + (f" {', '.join(saw)} saw through it." if saw else "")
    return f" Whoever meets {one['name']} in this passage feels at once that they are in the {mortal.REALMS[mortal.realm(level)]}, whatever was said or done before, and it shows in how they stand and speak. {seen(level)}" if seen(level) else ""


def seen(level: int) -> str:
    """What people make of somebody at this level."""
    if mortal.realm(level) == 1:
        return "A town knows the names of those who have built a Foundation. People stop haggling, stand back and make room."
    return realms().get(mortal.REALMS[mortal.realm(level)], {}).get("Seen", "")


def manner(one: dict, words: str, ask) -> bool:
    """Passing for less takes no roll in itself."""
    data, level = one["data"], one["body"]["level"]
    if not level or not MASK.search(words):
        return False
    how = ask(MANNER, f"What they do: {words}\nAnswer:", 'root ::= "MORTAL" | "WEAKER" | "SHOW" | "NO"')
    if how == "SHOW":
        data.pop("seems", None)
        data.pop("peered", None)
    if how not in ("MORTAL", "WEAKER"):
        return False
    data["seems"] = 0 if how == "MORTAL" else max(1, level - 1)
    data.setdefault("peered", {})
    return True


def read(scene, records: list[list[str]]) -> list[dict]:
    """Only the one who looked knows, and a second look gives no second roll."""
    from . import mind, roads
    one, rolls = scene.actor, []
    data = one["data"]
    for key, name, *_ in records:
        if key != "PEER" or "seems" not in data:
            continue
        if name.lower() == "shown":
            del data["seems"], data["peered"]
            break
        foe = scene.world.named(name, "person", near=scene.place["id"])
        if not foe or foe["place"] not in (scene.began["id"], scene.place["id"]) or foe["name"] in data["peered"] or mortal.realm(mind.level(foe)) <= mortal.realm(one["body"]["level"]):
            continue
        skill = max(("Deception", "Stealth"), key=lambda skill: mortal.able(one, skill)[2])
        roll = mortal.staked(mortal.check(one, skill, roads.hard(mind.level(foe), one)), f"to keep {foe['name']} from seeing how strong you are")
        data["peered"][foe["name"]] = not roll["passed"]
        rolls.append(roll)
    return rolls
