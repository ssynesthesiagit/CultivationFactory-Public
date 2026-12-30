"""What a traveller can follow, and what a day among strangers teaches them."""
from bisect import bisect
from collections import Counter
from functools import cache
from math import ceil
from random import Random
import re

from . import families, jungle, mind, mortal, peoples, spirits, treasures
from .world import DAY, HOUR, clock_label

TRADE, COURT, SEA = "Canal dialect", "Court speech", "Harbour pidgin"
STEPS = (3, 15, 60, 240)
ODDS = 15, 7, 3  # one in so many speaks the trade tongue, by the size of a town
NAMES = ("listening", "scraps", "broken", "fluent", "passes for a local")
FEELS = "{name} feels what people mean while they speak{by}, never the words, names or numbers."
LESSONS = """({name} has had {days} of lessons in {tongue}. It is {when}. How such lessons go here: {learnt} They have it now like this: {step}. Write these days in one go, with one moment close up in which a word of it goes in or goes wrong. \
What was going on before has gone on without them all that time: say in a sentence what came of it.)"""
GETS = ("{name} does not know it. What is said in it is only sounds, hands and faces to them: never write out or translate a sentence of it, and let them learn nothing from it that only words could tell.",
        "{name} knows scraps of it. Single words out of the list below come through, the rest is sound, and such words are all they can say in it.",
        "{name} speaks it brokenly. They get the gist, and now and then miss a name, a number or the fine print. Show that what they say in it comes out broken.")


@cache
def pages():
    out = {}
    for path in sorted(mortal.REGIONS.with_name("tongues").glob("*.md")):
        head, *sections = path.read_text().split("\n## ")
        name, *lines = head.strip().splitlines()
        page = out[name[2:]] = dict(line.split(": ", 1) for line in lines)
        for section in sections:
            kind, *rows = section.strip().splitlines()
            page[kind] = rows
    return out


def spirit(one):
    return one["data"].get("born", {}).get("people") == peoples.WALKS


def known(one):
    data = one["data"]
    if spirit(one):
        return {}
    home = mortal.region(data["region"])["speech"]
    out = {name: 60 for name in data["trained"] if name in pages()} | data.get("tongues", {})
    out[home[0]] = 240
    if COURT in home and (data["wealth"] == "Rich" or "Noble" in data["background"]):
        out[COURT] = 240
    return out


def speed(one):
    body = one["body"]
    return ((4, 8, 16, 48)[min(3, mortal.realm(body["level"]))] if body["level"] else 1) * (1 + mortal.mod(body["scores"]["INT"]) / 10)


def books(scene, one, kind="book"):
    return {spec["tongue"]: item for item in scene.items(one["id"]) if (spec := item["data"].get("treasure", {})).get("form") == kind and "tongue" in spec}


def learn(one, name, days):
    limit = 60 if "Looks" in pages()[name] else 240
    have = known(one).get(name, 0)
    if have < limit:
        one["data"].setdefault("tongues", {})[name] = min(limit, round(have + days * speed(one), 10))


def elapsed(scene):
    world, party = scene.world, scene.party["data"]
    days = (world.now - scene.listening) / DAY
    if days > 0:
        for one in (hero for hero in scene.living if not spirit(hero)):
            for name, rate in Counter([scene.speech, *books(scene, one)]).items():
                learn(one, name, days * rate)
        scene.listening, scene.speech = world.now, scene.land["speech"][0]
    if job := party.get("interpreter"):
        hired = world.thing(job["id"])
        if world.now >= job["until"] or hired["state"]:
            del party["interpreter"]
            if not hired["state"]:
                world.change(job["id"], place=job["home"])
        elif hired["place"] != scene.place["id"]:
            world.change(job["id"], place=scene.place["id"])


def size(scene):
    here = scene.city or scene.land
    return {"small": 0, "middling": 1, "great": 2, "vast": 3}.get(here.get("size"), here.get("level", 0) // 3)


def speaks(scene, person):
    if person["kind"] == "player":
        return {name for name, days in known(person).items() if days >= 60 and "Sound" in pages()[name]}
    data, home = person["data"], mortal.region(person["region"])["speech"]
    out = {home[0], scene.land["speech"][0]}
    role = f"{person['name']} {person['about']}".lower()
    office = re.search("official|magistrate|minister|prefect|clerk|governor|mandarin", role)
    abroad = office or "wares" in data or scene.place["data"].get("host") == person["id"] or re.search(r"\b(merchant|trader|innkeeper|guide|gate guard|gatekeeper|scholar|shopkeeper)\b|guard.*gate", role)
    if data.get("sect") or mind.level(person) >= 5 or not Random(person["id"]).randrange(2 if abroad else ODDS[min(2, size(scene))]):
        out.add(TRADE)
    if COURT in home and (office or "family" in data or re.search("noble|great house", role)):
        out.add(COURT)
    return out


def company(scene):
    """Whoever here shares a tongue with the hero, by id, and who speaks for them, if anybody does."""
    one, world, local = scene.actor, scene.world, scene.land["speech"][0]
    mine, shared, guide = speaks(scene, one), {}, ""
    mate = scene.leads and scene.leads["data"]["errand"].get("mate")
    for person in [*scene.living, *scene.people()]:
        if person is one:
            continue
        if spirits.speaks(world, person):
            if person["data"].get("bound") == one["id"]:
                guide = guide or FEELS.format(name=one["name"], by=f", through {person['name']}")
        elif both := mine & (their := speaks(scene, person)):
            shared[person["id"]] = f"{person['name']} ({min(both)})"
            if local in their and (person["kind"] == "player" or person["id"] == mate):
                guide = f"{person['name']} translates for {one['name']}."
    job = scene.party["data"].get("interpreter")
    if job and local in job["pair"] and mine.intersection(job["pair"]):
        who = world.thing(job["id"])
        guide = f"{who['name']} is paid to translate for {one['name']}. Secret: {who['hidden']}" + f" {one['name']} may notice where something is bent." * (known(one).get(local, 0) >= STEPS[0])
    return shared, guide


def follows(scene, minimum=15, target=None):
    if spirit(scene.actor) or known(scene.actor).get(scene.land["speech"][0], 0) >= minimum:
        return True
    shared, guide = company(scene)
    return bool(guide or (target["id"] in shared if target else shared))


def harder(scene, skill, target=None, words=""):
    asking = skill == "Investigation" and re.search(r"\b(ask\w*|question\w*|interview\w*|inquir\w*|gossip|rumours?)\b", words, re.I)
    if not (asking or skill in ("Persuasion", "Deception", "Intimidation", "Insight", "Performance")) or follows(scene, 60, target):
        return 0
    penalty = (8, 5, 2)[bisect(STEPS, known(scene.actor).get(scene.land["speech"][0], 0))]
    return penalty // 2 if skill == "Intimidation" else penalty


def page(scene):
    """What a stranger gets of the speech around them, for the game master."""
    one, name, local = scene.actor, scene.actor["name"], scene.land["speech"][0]
    if spirit(one):
        return "LANGUAGE\n" + FEELS.format(name=name, by="") if one["data"]["region"] != scene.land["key"] else ""
    step = bisect(STEPS, known(one).get(local, 0))
    if step >= 3:
        return ""
    source, dice = pages()[local], Random(f"{one['id']} {scene.world.now} {scene.last}")
    shared, guide = company(scene)
    out = [f"LANGUAGE\nPeople here speak {local}. {source['Sound']} {source['Manners']}", GETS[step].format(name=name),
           f"Of everybody here {name} can talk only with {', '.join(shared.values())}." if shared else f"Nobody here shares a tongue with {name}.", guide,
           f"Everybody else, named or new, whether they sell something, keep a house or beg, speaks {local} alone and understands no other."]
    if TRADE in speaks(scene, one) and not dice.randrange(ODDS[min(2, size(scene))]):
        out.append(f"One person who comes in new now may speak {TRADE}.")
    if step and not dice.randrange(4):
        out.append(f"Let this slip out of {name}'s mouth: {dice.choice(source['Slips'])}")
    words = ", ".join(row.replace(" | ", " = ") for row in dice.sample(source["Words"][:(64, 12, 32)[step]], 12))
    return " ".join(filter(None, out)) + f"\nWords of it, always exactly these. Use one where it would be heard. What they mean is for you alone: {words}"


def overheard(scene):
    """Two people near them speak between themselves, sure that nobody follows. What a tongue is worth to whoever has learned it."""
    party, one, local = scene.party["data"], scene.actor, scene.land["speech"][0]
    dice, mine = Random(f"{scene.world.reign} {scene.party['id']} {scene.lines[-1]['id'] if scene.lines else 0}"), known(one)
    if dice.randrange(10) or not families.town(scene):
        return ""
    others = [name for name, row in pages().items() if name != local and "Sound" in row]
    names = [name for name in others if spirit(one) or mine.get(name, 0) >= STEPS[1]]
    name = local if not spirit(one) and mine.get(local, 0) < STEPS[2] else dice.choice(names if names and dice.randrange(3) else others)
    rows = pages()[name]
    used = party.get("overheard", {}).get(name, [])
    left = [n for n in range(len(rows["Overheard"])) if n not in used]
    who, what = rows["Overheard"][n := dice.choice(left or [0])].split(" | ")
    start = f"(If strangers can be near them now: {who[0].lower()}{who[1:]} speak {name} between themselves, sure that nobody follows them. "
    if not spirit(one) and mine.get(name, 0) < STEPS[1]:
        return start + f"{one['name']} does not follow it. Show only how it sounds and one gesture that makes them curious. {rows['Sound']})"
    if not left:
        return ""
    party.setdefault("overheard", {}).setdefault(name, []).append(n)
    return start + (f"{one['name']} feels what it is about: {what})" if spirit(one) else f"{one['name']} follows every word. Let them say this: {what})")


def item(name, jade=False):
    text = "Hold to your forehead overnight with qi to learn it. The jade turns to dust." if jade else "Carry it to learn a day’s worth each day."
    return treasures.made(dict(kind="tongue", tongue=name, form="jade" if jade else "book", value_gt=80 if jade else 3,
                               name=name + (" jade tablet" if jade else " word book"), text=text))


def view(scene):
    one, world, local = scene.actor, scene.world, scene.land["speech"][0]
    if spirit(one):
        return {}
    mine, pack, town = known(one), books(scene, one), families.town(scene)
    if jungle.inside(scene):
        town = ""
    rows, school, friends = [], [], []
    for name, days in (dict.fromkeys([local, *pack], 0) | mine).items():
        source, step = pages()[name], bisect(STEPS, days)
        born = name not in one["data"].get("tongues", {}) and days == 240
        label = "born to it" if born else "reads it" if "Looks" in source and step == 3 else NAMES[step]
        rate = (name == local) + (name in pack)
        if rate and step < 4 and label != "reads it":
            left = ceil((STEPS[step] - days) / (rate * speed(one)))
            goal = "reading" if step == 2 and "Looks" in source else NAMES[step + 1]
            label += f" · {left} day{'s' if left != 1 else ''} to {goal}"
        rows.append(dict(name=name, step=label, words=source["Words"][:(0, 12, 32, 64, 64)[step]] if not born else []))
    if town and size(scene) and "market" not in scene.party["data"]:
        dice = Random(f"{world.seed} {town} tongues")
        own = [*scene.land["speech"], *[scene.land["script"]] * (size(scene) >= 2)]
        for name in [*own, *dice.sample(sorted(pages().keys() - {*own}), min(2, size(scene)))]:
            if mine.get(name, 0) < (60 if "Looks" in pages()[name] else 240):
                school.append(dict(name=name, book=name not in pack, jade=size(scene) >= 2 and "Sound" in pages()[name] and mine.get(name, 0) < 60))
    if one["data"].get("evening") != world.now // DAY:
        for person in scene.people():
            if not spirits.speaks(world, person) and world.bond(person["id"], one["id"]) > 0 and world.one("SELECT 1 FROM knows WHERE who=? AND thing=?", one["id"], person["id"]):
                friends.extend(f"Ask {person['name']} to teach me {name}" for name in sorted(speaks(scene, person)) if mine.get(name, 0) < 60)
    job = scene.party["data"].get("interpreter")
    return dict(rows=rows, school=school, friends=friends, hire=bool(town and mine.get(local, 0) < 60 and not job),
                hired=f"{world.thing(job['id'])['name']} until {clock_label(job['until'])}" if job else "",
                jade=list(books(scene, one, "jade")) if one["body"]["level"] else [])


def meant(scene, words):
    if not re.search(r"\b(teach|learn|lessons?|tongues?|languages?|speech|pidgin|dialect|cant)\b", words, re.I):
        return {}
    return {ask: ("tongue", "teach learn lesson lessons language speech tongue " + ask, "one evening, free") for ask in view(scene).get("friends", [])}


def act(scene, marks, choice):
    one, world, local = scene.actor, scene.world, scene.land["speech"][0]
    if choice.startswith("Ask "):
        name = choice.split(" to teach me ")[1]
        if world.now % DAY < 18 * HOUR:
            scene.on_time(marks, "until the next evening")
        one["data"]["evening"] = world.now // DAY
        learn(one, name, 3)
        scene.on_time(marks, "3 hours")
        return f"({one['name']} has asked for it: {choice}. They have spent the evening on it. {pages()[name]['Learnt']})"
    action, name, days = choice.split("|")
    days = int(days)
    if action == "use":
        marks.append(treasures.gone(world, books(scene, one, "jade")[name]))
        scene.on_time(marks, "until tomorrow morning")
        one["data"].setdefault("tongues", {})[name] = max(60, known(one).get(name, 0))
        return f"({one['name']} has slept with the jade tablet on their forehead. In the morning it is dust, and they speak {name} fluently.)"
    price = {"hire": 40 * days, "lesson": 60 * days, "book": 300, "jade": 8000}[action]
    if one["data"]["coin"] < price:
        return f"({one['name']} cannot pay for that.)"
    scene.on_coin(marks, one["name"], f"-{price} CC", name)
    if action == "hire":
        dice = Random(f"{world.seed} {families.town(scene)} interpreter")
        about, secret = dice.choice(pages()[local]["Interpreters"]).split(" | ")
        who = mortal.called(scene.land, dice, dice.choice("fm"))["name"]
        old = world.one("SELECT id FROM thing WHERE kind='person' AND name=? AND about=? AND place=? AND state=''", who, about, scene.place["id"])
        person = old["id"] if old else world.add("person", who, about, hidden=secret, region=scene.land["key"], place=scene.place["id"])
        world.learns(scene.ids, person)
        until = world.now + (18 * HOUR - world.now - 1) % DAY + 1 + (days - 1) * DAY
        scene.party["data"]["interpreter"] = dict(id=person, home=scene.place["id"], pair=[local, mortal.region(one["data"]["region"])["speech"][0]], until=until)
        return f"({who}, {about}, goes along with {one['name']} to interpret until {clock_label(until)}.)"
    if action == "lesson":
        learn(one, name, days * 3)
        scene.passes(world.now + days * DAY)
        return LESSONS.format(name=one["name"], days=f"{days} day{'s' if days != 1 else ''}", tongue=name, when=clock_label(world.now), learnt=pages()[name]["Learnt"],
                              step=NAMES[bisect(STEPS, known(one)[name])])
    bought = item(name, action == "jade")
    world.learns([one["id"]], treasures.lay(world, bought, one["id"], scene.land["key"]))
    return f"({one['name']} has bought a {bought['name']}.)"
