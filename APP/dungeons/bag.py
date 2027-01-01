"""What the party carries on one expedition. Real treasures go onto a hero's own sheet as soon as somebody gets them."""
from functools import lru_cache
import re

from factory_authoring import owner_items
from story import arena, mortal, treasures

EMPTY = dict(coin=0, provisions=1, keys=[], curios=[], treasures=[])


@lru_cache(maxsize=None)
def _pills(grade):
    return [r["name"] for r in owner_items.catalog()["consumables"]
            if treasures.GRADES.index(r["grade"]) in (grade - 1, grade) and treasures.HEALS.search(r["text"].replace("`", ""))]


def pill(rng, grade):
    """One that closes wounds, of what people of this grade carry or a grade below."""
    return treasures.made(dict(kind="consumable", item_name=rng.choice(_pills(max(1, grade)))), rng.randint(1, 2))


def add(state, run, finds):
    """Put them in and say what they are."""
    bag, coin = run["bag"], sum(find.get("coin", 0) for find in finds)
    bag["coin"] += coin
    names = [f"{coin} silver"] if coin else []
    for find in finds:
        if "provisions" in find:
            bag["provisions"] += find["provisions"]
            names.append("provisions for a night")
        elif "key" in find:
            bag["keys"].append(find["key"])
            names.append(f"the {find['key']}, which must fit something")
        elif "curio" in find:
            bag["curios"].append(find)
            names.append(find["curio"])
        elif "treasure" in find:
            item = find["treasure"]
            names.append(title(item))
            same = next((has for has in bag["treasures"] if has["name"] == item["name"] and "uses" in item["data"]), None)
            if same:
                _leave(state, run, same, same["data"]["uses"] + item["data"]["uses"])
            else:
                run["count"] += 1
                bag["treasures"].append(dict(item, id=str(run["count"]), text=treasures.text(item), holder=None))
    return listed(names)


def listed(names):
    return ", ".join(names[:-1]) + " and " + names[-1] if names[1:] else "".join(names)


def title(item):
    uses = item["data"].get("uses", 1)
    return item["name"] + (f" ({uses})" if uses > 1 else "")


def halve(finds):
    """What is left when something is broken open or torn out. Coin and keys do not mind."""
    left = []
    for find in finds:
        if "curio" in find and not find.get("wanted"):
            find = dict(find, worth=find["worth"] // 2)
        elif "treasure" in find:
            if not (uses := find["treasure"]["data"]["uses"] // 2):
                continue
            find = dict(treasure=dict(find["treasure"], data=dict(find["treasure"]["data"], uses=uses)))
        left.append(find)
    return left


def purse(run, event):
    """What there is to pay with, as the buttons say it."""
    bag = run["bag"]
    gift = min((c for c in bag["curios"] if not c.get("wanted")), key=lambda c: c["worth"], default=None)
    stake = event.get("stake", 10 * event["level"])
    return dict(key=event.get("clue") if event.get("key_room") in run["seen"] else event["key"] if event.get("key") in bag["keys"] else "",
                item="Give " + gift["curio"] if gift else "", empty=not gift,
                want="Give " + event["wants"] if event.get("wants") in [c["curio"] for c in bag["curios"]] else "",
                coin=f"{stake} silver" if bag["coin"] >= stake else "", provisions="Costs provisions" if bag["provisions"] else "")


def pay(run, event, price):
    bag = run["bag"]
    if price == "coin":
        bag["coin"] -= event.get("stake", 10 * event["level"])
    elif price == "provisions":
        bag["provisions"] -= 1
    elif price == "key" and event.get("key"):
        bag["keys"].remove(event["key"])
    elif price == "item":
        bag["curios"].remove(min((c for c in bag["curios"] if not c.get("wanted")), key=lambda c: c["worth"]))
    elif price == "want":
        bag["curios"].remove(next(c for c in bag["curios"] if c["curio"] == event["wants"]))


def _store(state):
    return owner_items.OwnerItemStore(state.combat.userdata_root / "owner_items")


def give(state, item, hero):
    """Onto this hero's sheet, off the sheet of whoever had it."""
    store = _store(state)
    if item["holder"]:
        store.remove(item["holder"], item["uid"])
    item.update(holder=hero and hero["id"], uid=hero and store.give(hero["id"], item["data"]["treasure"], pieces=item["data"].get("uses"))["item_uid"])


def _leave(state, run, item, left):
    """So many of them are left now, in the bag or on the sheet."""
    item["data"]["uses"] = left
    if left:
        give(state, item, next((h for h in run["party"] if h["id"] == item["holder"]), None))
    else:
        give(state, item, None)
        run["bag"]["treasures"].remove(item)


def usable(item, hero):
    """Between two fights it is only good for wounds, and for strength that is spent."""
    data = hero["data"]
    return "uses" in item["data"] and bool(data.get("hurt") and treasures.HEALS.search(item["text"])
                                           or any(data.get("spent", {}).values()) and treasures.RETURNS.search(item["text"]))


def use(state, run, item, hero):
    """Swallow one of them between two fights."""
    heals = treasures.HEALS.search(item["text"])
    marks = treasures.swallow(hero, item, mortal.roll(re.sub(" ", "", heals[1]))[0] if heals else 0)
    _leave(state, run, item, item["data"]["uses"] - 1)
    return f"{hero['name']} takes {item['name']}. " + " ".join(m["text"] + "." for m in marks)


def settle(state, run, actors):
    """What was drunk, thrown or burnt in a fight is gone."""
    for item in run["bag"]["treasures"][:]:
        actor = actors.get(arena.actor({"data": {"project": item["holder"]}})) if item["holder"] and "uses" in item["data"] else None
        if actor:
            pool = "resource:item." + treasures.record(item)["consumable_id"].rsplit(".", 1)[-1]
            left = min(item["data"]["uses"], actor.resources[pool])
            if left < item["data"]["uses"]:
                _leave(state, run, item, left)


def lose(state, run):
    for item in run["bag"]["treasures"]:
        give(state, item, None)
    run["bag"] = dict(EMPTY, provisions=0, keys=[], curios=[], treasures=[])
