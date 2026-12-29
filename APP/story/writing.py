"""Write down a finished technique. An original grows, while each copy keeps its own pages."""
from __future__ import annotations

from functools import lru_cache
import json
import re
from uuid import uuid4

from canonical_catalog.service import CanonicalCatalogAuthorityService
from combat.factory_compiler import compile_character, _dealt_damage_type
from rule_files import rule_json
from . import arts, libraries, manuals, mortal, purse, treasures
from .world import clock_label


@lru_cache(maxsize=1)
def _levels():
    return {row["canonical_talent_id"]: row["minimum_cl"] or 1
            for row in CanonicalCatalogAuthorityService(mortal.APP).list_talents()["records"]}


def _parts(one):
    records = rule_json(arts.RECORD)["mechanics"]
    return {part: records[part] for key in one["body"]["arts"] if key in records
            for part in records[key].get("split_into") or [key]
            if records[part]["kind"] in ("talent", "base_ability") and records[part].get("aspect_id") in manuals._ways()}


def _changes(row, base):
    if row["kind"] != "talent" or row["aspect_id"] != base["aspect_id"]:
        return False
    targets = (row.get("modifier") or {}).get("targets") or []
    zones = [effect["shape_spec"]["zone"] for effect in row.get("effects") or [] if effect.get("shape_spec")]
    upgrades = [key for upgrade in row.get("upgrades") or [] for key in upgrade.get("of") or []]
    return targets == [base["name"]] or zones == [base["mechanic_id"]] or upgrades == [base["mechanic_id"]]


def _damage(node):
    if isinstance(node, list):
        for part in node:
            yield from _damage(part)
    elif isinstance(node, dict):
        if node.get("type") in ("damage", "extra_damage") and len(node.get("damage_types") or []) > 1:
            yield from node["damage_types"]
        for part in node.values():
            yield from _damage(part)


def _design(base, built, option, damage):
    row = rule_json(arts.RECORD)["mechanics"][base]
    return {"base": base, "with": list(built), "aspect": row["aspect_id"],
            "cl": max(_levels().get(key.split("#")[0], 1) for key in (base, *built)),
            **({"option": option} if option else {}), **({"damage": damage} if damage else {})}


@lru_cache(maxsize=2048)
def _proof(base, built=(), option="", damage=""):
    """Try one page in isolation. The same action with several weapons is still one action."""
    key = "manual.proof.page"
    move = dict(_design(base, built, option, damage), id=key, name="Proof", says="")
    book = dict(id="manual.proof", aspect=move["aspect"], cl=move["cl"], techniques=[move])
    sheet = {"identity": {"cultivation_level": move["cl"], "path": "Qi Cultivation", "key_ability": "WIS"},
             "ability_scores_and_statistics": {"primary_resource": {"name": "Qi", "maximum": 30}, "hit_points": {"maximum": 30}},
             "aspects_and_talents": {}, "manuals": [{"id": book["id"], "book": book, "learned": [key]}],
             "equipment": [{"starting_kit": {"items": [{"item_id": f"tianxia.mortal.weapon.{arm}", "wielded": True}
                                                        for arm in ("jian", "bi_shou", "gun", "qiang", "shou_fu", "gong")]}}]}
    actions = compile_character(sheet, actor_id="actor:reader")["action_catalog"]
    found = [row for row in actions if (row["parameters"].get("typed") or {}).get("source") == key]
    if len({row["display_name"].split(":")[0] for row in found}) == 1:
        return manuals.library.made_of(key, sheet)


def _choices(parts, base, built):
    row = parts[base]
    options = row.get("options") or []
    # A lone augment (e.g. prolonging an area) follows the art. It cannot stand in its place.
    if len(options) < 2 and not (options and (options[0].get("only_with") or all(e["type"] == "on_event" for e in row.get("effects") or []))):
        options = [{"label": "", "effects": row.get("effects")}]
    required = {_dealt_damage_type((parts[key].get("modifier") or {}).get("precondition")) for key in built} - {None}
    for option in options:
        damages = list(dict.fromkeys(_damage([option.get("effects") or row.get("effects"), *(parts[key] for key in built)])))
        for damage in damages or [""]:
            if required and damages and required != {damage.upper()}:
                continue
            if made := _proof(base, tuple(built), option["label"], damage):
                yield {"option": option["label"], "damage": damage, "made": made}


def offers(one, base="", built=()):
    """Only the next choice is tried, and only when the writer opens or changes the page."""
    moves = {key: manuals.library.techniques()[key] for key in one.get("data", {}).get("movements", ())}
    if base in moves:
        move = moves[base]
        size = 1 + len(move.get("with", ()))
        return dict(more=[], choices=[dict(option="", damage="", made=manuals.library.made_of(base))],
                    about=[move["says"]], name=move["name"], aspect=move["aspect"], days=2 * size, price=10 * size)
    parts = _parts(one)
    if not base:
        return [dict(key=key, name=m["name"]) for key, m in moves.items()] + [dict(key=key, name=row["name"]) for key, row in parts.items()
                if (row.get("activation") or {}).get("economy") not in (None, "passive", "linked_modifier")
                and not row.get("modifier") and next(_choices(parts, key, ()), None)]
    groups = {(parts[key].get("modifier") or {}).get("group") for key in built} - {None}
    more = [dict(key=key, name=row["name"]) for key, row in parts.items() if key not in built and _changes(row, parts[base])
            and (row.get("modifier") or {}).get("group") not in groups and next(_choices(parts, base, [*built, key]), None)] if len(built) < 3 else []
    return dict(more=more, choices=list(_choices(parts, base, built)), about=[arts.art(key)["about"] for key in (base, *built)],
                name=parts[base]["name"], aspect=parts[base]["aspect_id"], days=2 * (1 + len(built)), price=10 * (1 + len(built)))


def originals(scene):
    return [item for item in manuals.books(scene) if (spec := item["data"]["treasure"]).get("original")
            and spec["book"]["author"] == scene.actor["id"]]


def view(scene):
    return [dict(id=item["id"], name=book["name"], about=book["about"], fights=book.get("fights", ""),
                 ways=manuals.library.ways(book), pages=len(book["techniques"]))
            for item in originals(scene) for book in [item["data"]["treasure"]["book"]]]


def spec(book, original=False):
    return dict(kind="manual", teaches="techniques", id=book["id"], aspect=book["aspect"], state="whole",
                book=book, original=original, copy="Loose Sheet" if book["form"] == "paper" else "Original" if original else "Hand Copy")


def _spend(scene, marks, days, gold, title):
    scene.on_coin(marks, scene.actor["name"], f"-{gold} GT", title)
    scene.on_time(marks, f"{days} days")
    mortal.rest(scene.actor, True)


def _give(scene, marks, item):
    world, one = scene.world, scene.actor
    number = treasures.lay(world, item, one["id"], scene.land["key"])
    world.learns([one["id"]], number)
    scene.given.add(number)
    marks.append({"type": "got", "text": f"{one['name']} now carries {item['name']}"})


def _update(world, old, item):
    world.change(old["id"], name=item["name"], about=item["about"], data=old["data"] | item["data"])


def retitle(scene, chosen):
    number, title = chosen.split(" ", 1)
    old = next(item for item in originals(scene) if item["id"] == int(number))
    book = old["data"]["treasure"]["book"] | {"name": title}
    _update(scene.world, old, treasures.made(spec(book, True), known=True))


def record(scene, marks, chosen):
    one, draft = scene.actor, json.loads(chosen)
    base, built = draft["base"], draft.get("with", [])
    option, damage = draft.get("option", ""), draft.get("damage", "")
    move = manuals.library.techniques()[base] if base in one["data"].get("movements", ()) else None
    parts = _parts(one)
    if not move and (len(built) > 3 or any(not _changes(parts[key], parts[base]) for key in built)):
        return None, "(Choose up to three talents that change this art.)"
    made = move or next((row["made"] for row in _choices(parts, base, built) if (row["option"], row["damage"]) == (option, damage)), None)
    if not made:
        return None, "(Choose one use of the art for this page.)"
    old = next((item for item in originals(scene) if item["id"] == draft.get("item")), None)
    if draft.get("item") and not old:
        return None, "(You need the original to add a page.)"
    book = old["data"]["treasure"]["book"] if old else dict(id=f"manual.own.{uuid4().hex}", author=one["id"], by=one["name"],
                                                               land=scene.land["key"], techniques=[], about="A notebook bound in thread.")
    pages = book["techniques"]
    if len(pages) == 8:
        return None, "(The book is full.)"
    size = 1 + len(move.get("with", ()) if move else built)
    if one["data"]["coin"] < 10 * size * mortal.COINS["GT"]:
        return None, f"(This page takes {10 * size} GT.)"
    title = draft.get("name") or (move["name"] if move else arts.art(base)["name"])
    page = dict(move or _design(base, built, option, damage), id=f"{book['id']}.{len(pages) + 1}", name=title,
                says=draft.get("says") or (move["says"] if move else arts.gist(arts.art(base)["about"])))
    pages = [*pages, page]
    book.update(name=draft.get("title") or book.get("name") or f"{one['name']}'s {title}", about=draft.get("about") or book["about"],
                aspect=pages[0]["aspect"], cl=min(row["cl"] for row in pages), techniques=pages)
    legacy = len(pages) >= 4 and len(manuals.library.ways(book)) >= 2
    book["form"] = "legacy" if legacy else "book" if len(pages) >= 3 else "paper"
    if legacy:
        book["fights"] = draft.get("fights") or book.get("fights", "")
    _spend(scene, marks, 2 * size, 10 * size, book["name"])
    item = treasures.made(spec(book, True), known=True)
    if old:
        _update(scene.world, old, item)
        marks.append({"type": "got", "text": f"{title} is now in {book['name']}."})
    else:
        _give(scene, marks, item)
    return None, (f"({one['name']} spent {2 * size} days and {10 * size} GT writing {title} in {book['name']}. {page['says']} "
                  f"It is {made}. {item['about']} It is {clock_label(scene.world.now)}. Show the work of those days. Use only the techniques named here.)")


def copy(scene, marks, chosen):
    book = next(item["data"]["treasure"]["book"] for item in manuals.books(scene) if item["id"] == int(chosen))
    pages = len(book["techniques"])
    if scene.actor["data"]["coin"] < 2 * pages * mortal.COINS["GT"]:
        return None, f"(The copy takes {2 * pages} GT.)"
    _spend(scene, marks, pages, 2 * pages, book["name"])
    _give(scene, marks, treasures.made(spec(book), known=True))
    return None, f"({scene.actor['name']} copied {book['name']} by hand in {pages} day{'s' if pages > 1 else ''} for {2 * pages} GT. {manuals.describe(book)['says']} It is {clock_label(scene.world.now)}.)"


def give(scene, marks, chosen):
    item, who = map(int, chosen.split())
    book = next(row for row in manuals.books(scene) if row["id"] == item)
    holder = next(row for row in [*scene.living, *scene.people()] if row["id"] == who)
    scene.hand(marks, book, holder)
    return None, f"({scene.actor['name']} gave {book['name']} to {holder['name']}. {book['about']} Show how it changes hands.)"


def _shelve(world, lib, book):
    floor = min(len(lib["floors"]), manuals.describe(book)["grade"])
    key = f"shelf {lib['land']} {lib['title']} {floor}"
    gifts = world.setting(key, {})
    if book["id"] not in gifts or len(gifts[book["id"]]["book"]["techniques"]) < len(book["techniques"]):
        world.set(key, gifts | {book["id"]: spec(book)})
    return floor


def leave(scene, marks, chosen):
    one, lib = scene.actor, libraries.here(scene)
    item = next(item for item in manuals.books(scene) if item["id"] == int(chosen))
    floor = _shelve(scene.world, lib, item["data"]["treasure"]["book"])
    gifts = one["data"].setdefault("gifts", {})
    gifts[lib["title"]] = max(floor, gifts.get(lib["title"], 0))
    scene.world.change(item["id"], holder=None, state="given")
    marks.append({"type": "gave", "text": f"{item['name']} stands in {lib['title']}, floor {floor}. You may read there whenever you like."})
    return None, f"({one['name']} gave {item['name']} to {lib['title']}. The keeper opens the stairs through floor {floor} for good.)"


def inherit(scene, one):
    ruins = scene.world.setting("ruins", [])
    places = [lib for lib in libraries.every(scene.land["key"]).values() if lib["kind"] != "shelf" and lib["town"] not in ruins]
    if places:
        for item in scene.world.things("kind='item' AND json_extract(data,'$.treasure.original') AND json_extract(data,'$.treasure.book.author')=?", one["id"]):
            _shelve(scene.world, mortal.chance.choice(places), item["data"]["treasure"]["book"])


def page(scene):
    sold = scene.world.setting(f"books sold {scene.land['key']} {purse.place(scene)}", {})
    return " ".join(f"Strangers here may have read {title} and learned how {author} fights. {style}" for title, author, style in sold.values())


def meant(scene, words, ask):
    """The same page, with the first use of the art unless another was named."""
    if not re.search(r"\b(write down|write up|record|put (?:down|in writing)|write .+ (?:in|into|down))\b", words, re.I) or not scene.actor["body"]["level"]:
        return
    one, said = scene.actor, words.lower()
    choices = offers(one)
    named = [row for row in choices if row["name"].lower() in said]
    if not named:
        picked = ask("Which art does the player write down? Answer with its exact name or NOTHING for another deed.",
                     f"Arts: {', '.join(row['name'] for row in choices)}\nPlayer: {words}\nAnswer:",
                     "root ::= " + " | ".join(json.dumps(name) for name in ["NOTHING", *(row["name"] for row in choices)]))
        named = [row for row in choices if row["name"] == picked]
    if not named:
        return
    base, built = max(named, key=lambda row: len(row["name"]))["key"], []
    while True:
        choice = offers(one, base, built)
        if not (talent := next((row for row in choice["more"] if row["name"].lower() in said), None)):
            break
        built.append(talent["key"])
    use = max(choice["choices"], key=lambda row: sum(bool(row[k]) and row[k].lower() in said for k in ("option", "damage")))
    books = view(scene)
    book = next((row for row in books if row["name"].lower() in said), None)
    title = re.search(r"""(?:book (?:named|called)|(?:in|into) (?:my |the )?book) ["“]([^"”]+)["”]""", words, re.I)
    if not book and not title and "new book" not in said:
        book = next((row for row in books if row["pages"] < 8), None)
    return "scribe", json.dumps({"item": book and book["id"], "title": title[1] if title else "", "base": base, "with": built, **use})
