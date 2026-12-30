"""Each player reads their own passages. Only visible acts and audible speech cross the table."""
import json
import re

from .world import tale

TELLS = """One short English sentence, present tense. Only the player’s visible act or indirect speech. The bystander is "you". Leave out motives, plans, thoughts, feelings, discoveries, results and what anyone sees, hears or is told. No outward act means NONE.
I turn the hem and find a key → Lin turns the hem.
I decide to leave → NONE.
I tell him I'll return → Lin tells you he'll return.
I offer you a hand → Lin holds a hand out to you.
I rub my eyes to see the mark → Lin rubs her eyes."""
ASK = """Bystander: {reader}
{name} writes: {words}
Keep the exact gesture. Begin with {name}, or NONE."""
ACT = r'''root ::= ("NONE" | %s " " word (" " word){0,15}) "."
word ::= [A-Za-zÀ-ž0-9\-’',]+'''
QUOTE = re.compile(r'(^|(?<=[.!?…,]\s)(?<!think,\s)(?<!wonder,\s)(?<!remember,\s)|(?:(?:\bI |\band |\bthen )(?:say|ask|tell|call|cry|shout|speak|whisper|reply|answer|mutter|yell|warn)|\b(?:saying|asking|calling|shouting|whispering))\b[^"“.!?]*?)?["“]([^"”]+)["”]', re.I)


def notice(one: dict, reader: dict, words: str, say) -> str:
    """Only the move goes in. Quoted words never go to the model and only direct speech passes verbatim."""
    name = one["name"]
    if not words:
        return f"{name} comes in, wearing {one['data']['wears'].rstrip('.')}."
    said = " ".join(m[2] for m in QUOTE.finditer(words) if m[1] is not None)
    move = QUOTE.sub(lambda m: "" if m[1] is not None else "something", words).strip(" .,!?")
    body = say(TELLS, ASK.format(reader=reader["name"], name=name, words=move), ACT % json.dumps(name, ensure_ascii=False)).strip() if move else ""
    if body == "NONE.":
        body = ""
    if not said:
        return body
    head = body or name + " says,"
    room = 45 - len(head.split())
    if len(said.split()) > room:
        said = " ".join(said.split()[:room]) + "…"
    return f'{head} “{said}”'


def together(one: dict, other: dict) -> bool:
    """Two people on the same stair can see one another only at the same obstacle."""
    if one["place"] != other["place"] or one["state"] or other["state"]:
        return False
    a, b = one["data"], other["data"]
    if "climbing" in (a["trial"], b["trial"]):
        return a["trial"] == b["trial"] and a["sect"] == b["sect"] and all(a["climb"][key] == b["climb"][key] for key in ("bell", "event"))
    return not {"weighing", "offered"} & {a["trial"], b["trial"]}


def reads(line: dict, player: int, name: str) -> dict | None:
    """This line as it stands on the page of a player whose character has this ``name``, and None if it does not stand there."""
    data, own = json.loads(line["data"] or "{}"), line["who"] in (None, player)
    if line["kind"] == "gm":
        told, offer = data.pop("eyes", {}), data.pop("offers", {}).get(str(player), {})
        text = line["text"] if own else told.get(str(player))
        if not own:
            if text and data.get("to") != player:
                return {**line, "kind": "note", "text": text, "data": {"type": "sight"}}
            data = {"to": player}
        return {**line, "text": text, "data": {**data, **offer} or None} if text else None
    if not own:
        return None
    if data.get("type") == "go" and " comes to " in line["text"]:  # the others read it as it looks to them
        came, _, to = line["text"].partition(" comes to ")
        return {**line, "text": f"You come to {to}", "data": data} if came == name else None
    return {**line, "data": data or None}


def told(world, one: dict, many: int = -1) -> list[dict]:
    """The last passages that somebody has read, the newest first."""
    rows = world.rows(f"SELECT * FROM line WHERE {tale(one)} AND kind='gm' ORDER BY id DESC LIMIT ?", many)
    return [read for row in rows if (read := reads(row, one["id"], one["name"]))]
