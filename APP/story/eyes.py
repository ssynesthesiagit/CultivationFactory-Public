"""Everybody reads the story through the eyes of their own character.

A passage is written for whoever has acted, who is "you" in it. Each of the others who are there reads the same moment told anew, with themselves as "you": what they see and hear of it, and nothing that only the first can know.
What a friend has typed, and the friend's dice, stay on the friend's own page. A line keeps the tellings under ``eyes``, by player, and under ``offers`` what each of them could do next."""
import json

from . import peoples
from .world import tale

TELLS = """You retell one passage of a story for another reader. Several people play in this story together, and each reads it through the eyes of their own character, who is "you" on their page. You get the passage as it was written for one of them, and you write the same moment as another one of them lives through it.
Everything that a bystander sees and hears stays: what is done, by whom, to whom, and what is said, word for word. Everything that only the first one can know goes: what they think, feel, notice, remember, want or plan, where they come from, what they carry unseen, what somebody whispers to them. Where that leaves a gap, the story just goes on, and nothing hints that something was left out.
What tells the reader what a thing or a person is, or what a sign means, stays too, said outright in the story's own voice, so that the new reader can follow just as well: "You know these bells: they ring when a boat goes down" becomes "Such bells ring when a boat goes down."
You add nothing: no deed, no word, no person, no thing that the passage does not have. You answer with the passage alone, in the plain words and short paragraphs of the original."""

ASK = """THE READER, who is "you" on the new page: {reader}
THE ONE FOR WHOM IT WAS WRITTEN, who is "you" there: {actor}
{others}
WHAT THE READER HAS READ LAST
{last}

{did}THE PASSAGE, WRITTEN FOR {NAME}
{passage}

Now write this moment for {read}. "You" is {read} and nobody else, also where the passage speaks of {read} by name or as a stranger. {name} is always called {name}, {he}, or {his} name again where it could be misunderstood. Tell first what {name} does or says there, as {read} sees and hears it, then what comes of it. At most as long as the passage. {read} does and says only what stands in the passage.{since}"""

SINCE = " The line that begins with ◇ stays as it is."
ARRIVES = """THE READER, who is "you" on the page: {reader}
WHO COMES IN: {actor}, in {wears}
{others}
WHAT THE READER HAS READ LAST
{last}

{name} walks in on this just now, and to {read} {he} is a stranger. Go on from there for {read}, in two or three sentences, 30 to 60 words together: how {name} comes in, and what one sees of {him}. Stop there, before anybody speaks or meets anybody's eye. You tell of {name} alone, with no word about what the others look like, where they stand or what they do, nor about the place, and whoever {name} is or was before is for {him} to tell. Begin with the name of {name}."""

STANDS = """(What was told last to those who are there. "You" in it is {name}, and only {name} knows what "you" thinks or remembers. All of this has just happened, and they are where it has left them.
{text})
"""


def _is(one: dict) -> str:
    return f"{one['name']}, {peoples.called(one)} of {one['data']['age']}"


def question(one: dict, reader: dict, others: list[dict], last: str, passage: str, words: str = "", arrives: bool = False) -> str:
    """What the storyteller is asked, so that ``reader`` reads what was written for ``one``, who has done it with these ``words`` or comes in with it."""
    he, him, his = {"f": ("she", "her", "her"), "m": ("he", "him", "his")}.get(one["data"]["lean"], ("it", "it", "its"))
    names = dict(name=one["name"], read=reader["name"], he=he, him=him, his=his, reader=_is(reader), actor=_is(one), others=f"ALSO THERE: {'; '.join(map(_is, others))}\n" if others else "", last=last or "(nothing yet)")
    if arrives:
        return ARRIVES.format(wears=one["data"]["wears"], **names)
    return ASK.format(did=f"WHAT {one['name'].upper()} SET OUT TO DO\n{words}\n\n" if words else "", NAME=one["name"].upper(), passage=passage, since=SINCE if "◇" in passage else "", **names)


def reads(line: dict, player: int, name: str) -> dict | None:
    """This line as it stands on the page of a player whose character has this ``name``, and None if it does not stand there."""
    data, own = json.loads(line["data"] or "{}"), line["who"] in (None, player)
    if line["kind"] == "gm":
        told, offer = data.pop("eyes", {}), data.pop("offers", {}).get(str(player), {})
        text = line["text"] if own else told.get(str(player))
        return {**line, "text": text, "data": {**data, **offer} or None} if text else None
    if not own and line["kind"] in ("you", "ask", "aside", "look", "roll"):
        return None
    if data.get("type") == "go" and " comes to " in line["text"]:  # the others read it as it looks to them
        came, _, to = line["text"].partition(" comes to ")
        return {**line, "text": f"You come to {to}", "data": data} if came == name else None
    return {**line, "data": data or None}


def told(world, one: dict, many: int = -1) -> list[dict]:
    """The last passages that somebody has read, the newest first."""
    rows = world.rows(f"SELECT * FROM line WHERE {tale(one)} AND kind='gm' ORDER BY id DESC LIMIT ?", many)
    return [read for row in rows if (read := reads(row, one["id"], one["name"]))]


def stands(world, party: int) -> str:
    """How it stands there, for the game master, when somebody comes in who has read nothing of it."""
    last = world.one("SELECT who,text FROM line WHERE party=? AND kind='gm' ORDER BY id DESC LIMIT 1", party)
    return STANDS.format(name=world.thing(last["who"])["name"], text=last["text"]) if last else ""
