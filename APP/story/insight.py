"""What somebody has lived through, and what they come to understand of it while they cultivate.

A win over somebody as strong, the edge of death, a war to its end, a book, a teacher, a far place or a loss stays with whoever has qi (``keeps``). They turn one
of these over while they gather qi (standing.cultivate), and after enough hours a roll decides whether it comes together (``dawns``). What does is an insight, and
theirs for good: a name, what it comes from, and a die that is thrown with every breakthrough from then on. The dice are the Bible's; a fall, a storm and a grave
wound that has healed give one at once (``gains``).
"""
from __future__ import annotations

from . import mortal

DICE = ("1d4", "1d6", "1d8", "1d10")
TAKES = dict(zip(DICE, (4, 8, 16, 24)))  # hours of sitting until it can come together
NAMES = """Somebody has sat for hours with a thing that they have lived through, and understands something about cultivation now that they did not before. You read what it was and the image of their Way, and give the insight its name, as they would say it to a friend: three to six words, with something in it that one can see, hear or touch, taken out of what happened. No names of people, and nothing that is in a name they have given before.

""" + "\n\n".join(f"What it was: {what}\nThe image of their Way: {image}\nNames they have given before: {had}\nThe insight: {name}" for what, image, had, name in (
    ("Shen Lan beat Han Bo, level 7, at the Reed Gate", "Wind-Wood", "none", "The Fist That Arrived Late"),
    ("Kuro lay dying at the Salt Stair", "Mountain", "The Wall Before Level 3", "Nine Breaths on Wet Stone"),
    ("Mei Ruo read the Ledger of Cinders to its end", "Fire", "Ash on a White Sleeve; The Lamp Nobody Lit", "The Missing Eleventh Leaf"),
    ("Batu lost Old Hu", "Earth", "none", "A Cup Still Warm"),
    ("Ishana came through the Drowned Orchard", "Water", "Two Oars, One Splash", "Apples Under the Ice"),
    ("Tan Wei learned from Mother Quill, who sat beside them for days", "Thunder", "none", "Count the Rain, Then Strike")))


def gains(one: dict, name: str, source: str, die: str) -> list[dict]:
    """Something is understood for good. ``source`` goes on from their name, or from "you"."""
    one["data"]["light"] = [*one["data"].get("light", []), {"name": name, "from": source, "die": die}]
    return [{"type": "done", "text": f"An insight: {name}. {die} more on every later breakthrough", "who": one["id"]}]


def keeps(one: dict, key: str, what: str, step: int) -> list[dict]:
    """Something that they have lived through stays with them, each thing once, and again only as long as nothing has come of it and there is more in it now.
    ``what`` goes on from their name, or from "you"; ``step`` is how much there is in it, by the die."""
    data = one["data"]
    mulls = data.get("mulls", [])
    had = next((each for each in mulls if each["key"] == key), None)
    if not one["body"]["level"] or key in data.get("drew", ()) or had and DICE.index(had["die"]) >= step:
        return []
    new = {"key": key, "what": what, "die": DICE[step], "sat": had["sat"] if had else 0}
    data["mulls"] = [new if each is had else each for each in mulls] + [new] * (not had)
    return [{"type": "done", "text": f"This stays with you: you {what}. Turn it over while you cultivate", "who": one["id"]}]


def beaten(one: dict, level: int, whom: str) -> list[dict]:
    """A win over somebody as strong or stronger, once at every level: the further above them, the more there is in it."""
    above = level - one["body"]["level"]
    return keeps(one, f"win {one['body']['level']}", f"beat {whom}", min(3, (above + 1) // 2)) if above >= 0 else []


def dying(one: dict, place: str) -> None:
    """They have gone down for good, unless somebody or their own body brings them back. Whoever comes back has it with them, once in every realm."""
    keeps(one, f"dying {mortal.realm(one['body']['level'])}", f"lay dying at {place}", 1)


def turned(one: dict, key: str = "") -> dict | None:
    """What they turn over while they sit: what they have chosen, or whatever they were at."""
    mulls = one["data"].get("mulls", [])
    return next((each for each in mulls if each["key"] == key), mulls[0] if mulls else None)


def against(one: dict, this: dict) -> int:
    """What the roll for it is against. The more there is in it, and the more somebody has understood already, the harder."""
    return 12 + 2 * DICE.index(this["die"]) + len(one["data"].get("light", []))


def named(one: dict, key: str, hours: int, image: str, ask) -> str:
    """The name of the insight that may come of these hours. "" if it takes longer."""
    this = turned(one, key)
    return ask(NAMES, f"What it was: {one['name']} {this['what']}\nThe image of their Way: {image}\nNames they have given before: {'; '.join(each['name'] for each in one['data'].get('light', [])) or 'none'}\nThe insight:", "root ::= [A-Z] [A-Za-z ,'-]{5,40}").strip(" ,'-") if this and this["sat"] + hours >= TAKES[this["die"]] else ""


def dawns(one: dict, this: dict, hours: int, name: str) -> tuple[dict | None, list[dict], str]:
    """So many hours more with it. Returns the roll, if they were enough for one, what the player should be told, and what the game master is."""
    data, who = one["data"], one["name"]
    data["mulls"] = [this, *(each for each in data["mulls"] if each is not this)]
    this["sat"] += hours
    over = f" All the while they turned one thing over: {who} {this['what']}."
    if this["sat"] < TAKES[this["die"]]:
        return None, [], over + " It has not come together yet. Show one thing about it that they had not noticed before."
    roll = mortal.staked(mortal.check(one, "Cultivation", against(one, this)), f"an insight for good, {this['die']} on every later breakthrough")
    if not roll["passed"]:
        this["sat"] = TAKES[this["die"]] // 2
        return roll, [], over + " It was nearly there, and then it was gone, and they will have to go over half of it again. Show what they almost had hold of."
    data["mulls"].remove(this)
    data["drew"] = [*data.get("drew", []), this["key"]]
    return roll, gains(one, name, this["what"], this["die"]), over + f" In the last of those hours it came together, and they call it \"{name}\". Show that moment up close: the one small thing in what happened that it all hung on, and what they know now about how qi moves that they did not know before."


def sheet(one: dict) -> list[str]:
    """For the game master: the latest of what they have come to understand."""
    return [f"Insights that {one['name']} has had while cultivating, by the names they gave them: " + "; ".join(f"\"{each['name']}\" ({one['name']} {each['from']})" for each in light[-4:])] if (light := one["data"].get("light")) else []


def view(one: dict) -> list[dict]:
    """What the player can turn over, the one that they are at first."""
    return [{**each, "takes": TAKES[each["die"]], "dc": against(one, each)} for each in one["data"].get("mulls", [])]
