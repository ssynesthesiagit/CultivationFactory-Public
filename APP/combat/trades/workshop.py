"""Harvest, Alchemy and Formations together: one page, one shelf, one purse and one calendar.

Each trade knows its own rules and answers an act with a receipt.  Here a receipt becomes what it means for the
character: money, days, CP, HP, what was gained and used up, in one way for all three.  ``purse`` in the record counts
what has changed since: ``cc`` (Copper Cash) and ``lss`` for good, ``cp`` and ``hp`` until the next Long Rest.
"""
from __future__ import annotations

import copy
import json
import random
import re

from factory_authoring.owner_items import OwnerItemStore

from ..table_advance import known
from . import alchemy, formations, harvest, health, maximum_hp
from .harvest_taking import MATERIALS, UNIQUE, lot, seen

TRADES = {"harvest": harvest, "alchemy": alchemy, "formations": formations}
ASPECTS = {"harvest": "harvesting_gathering", "alchemy": "alchemy", "formations": "formations"}
# Lots, time, finds and deeds that somebody at the table hands out. A player away from it has to earn them.
GIVEN = {
    None: {"rest", "time", "give"},
    "harvest": {"find", "salvage", "breakthrough", "advance", "rest"},
    "alchemy": {"page", "illness", "ashes", "death", "duel", "advance", "rest"},
    "formations": {"victory", "witness", "gain", "lose", "advance", "rest"},
}
# Work of the alchemist that takes real time. Every other act of the three trades turns its own calendar.
TAKES_TIME = {"last", "formula", "shelf", "find", "mend", "transfer", "virtue"}
PAYS = {"furnace", "page", "buy", "order", "formula"}
# What can be done with a Lot on the shelf itself: where to ask, the act and its words.
USES = (("sell", "sell", "Sell it"), ("seal", "seal", "Seal it"), ("cool", "shift", "A week in the dew jar"), ("warm", "shift", "A week in the drying shed"),
        ("poultice", "poultice", "Make a poultice"), ("study", "study", "Draw it for your Herbal"))  # fmt: skip
WORDS = dict(lss="LSS", hp="HP", cp="CP", ap="AP", favour="Favour", inspiration="Inspiration", exhaustion="Exhaustion", life="years of your life")


def _count(key, n):
    return f"{n:,} {'year of your life' if (key, n) == ('life', 1) else WORDS[key]}"


def roll(n, sides):
    return [random.randint(1, sides) for _ in range(n)]


def owned(sheet):
    """The trades of this character, in the order of the page."""
    have = known(sheet)["aspects"]
    return [trade for trade, aspect in ASPECTS.items() if f"tianxia.aspect.{aspect}" in have]


def _sheet(record, sheet, trade):
    return {**sheet, "unique": record.get("unique", {})} if trade == "harvest" else sheet


def _name(sheet):
    return sheet["identity"].get("display_name") or sheet["identity"].get("name")


def _pools(record, sheet):
    """Maximum HP and CP as they are now."""
    block = sheet["ability_scores_and_statistics"]
    resource = block.get("primary_resource") or {}
    resource = next(iter(resource.get("definitions") or ()), resource)
    return dict(hp=maximum_hp(record, block["hit_points"]["maximum"], sheet["identity"]["cultivation_level"]), cp=resource.get("max") or resource.get("maximum") or 0)


def _taels(cc):
    """120 Copper Cash are 1 GT 2 ST."""
    count = dict(GT=cc // 100, ST=cc % 100 // 10, CC=cc % 10)
    return " ".join(f"{n:,} {unit}" for unit, n in count.items() if n) or "0 GT"


def _opened(record, trade):
    """Whether the trade has a calendar yet: an array master begins with the first flags."""
    return trade != "formations" or "day" in record.get("formations", {})


# The page ----------------------------------------------------------------------------------------


def _uses(record, sheet):
    """For each Lot what a harvester can do with it, if it can be done now."""
    rows = [[] for _ in record["lots"]]
    for place, name, title in USES:
        for i, offer in enumerate(harvest.offers(record, _sheet(record, sheet, "harvest"), place)):
            if offer["fits"]:
                args = {"indices": [i], **({"way": place} if name == "shift" else {})} if name in ("seal", "shift") else {"index": i}
                rows[i].append(dict(act=name, args=args, title=title, available=True, why=None, gives=offer["words"]))
    return rows


def _ladder(trade):
    rows = harvest.TABLE["ranks"] if trade == "harvest" else TRADES[trade].RULES["ranks"]
    return [dict(name=row["name"].split(". ")[-1], deed=row["deed"], opens=row["opens"]) for row in rows]


def _table():
    """What somebody at the table can hand out by name."""
    deeds = [(key, words) for keys, row in zip(formations.DEEDS, formations.RULES["ranks"]) for key, words in zip(keys, row["deed"].split(", and ") if len(keys) > 1 else [row["deed"]])]
    return dict(pages=[*alchemy.RECIPES, *alchemy.RULES["last_shelf"]], illnesses=[row["name"] for row in alchemy.RULES["illnesses"]], deeds=[[key, words[0].upper() + words[1:]] for key, words in deeds])


def page(record, sheet, money, *, open_book):
    """Everything the page shows. ``money``: what the character has, in Copper Cash. ``open_book``: at the table also what
    the character has not found out yet."""
    purse, pools, trades = record.get("purse", {}), _pools(record, sheet), owned(sheet)
    views = {trade: TRADES[trade].view(record, _sheet(record, sheet, trade), **({} if trade == "harvest" else {"open_book": open_book})) for trade in trades}
    body = health(record, sheet["ability_scores_and_statistics"]["hit_points"]["maximum"], sheet["identity"]["cultivation_level"])
    uses = _uses(record, sheet) if "harvest" in trades else [[] for _ in record["lots"]]
    return dict(
        name=_name(sheet), level=sheet["identity"]["cultivation_level"], open_book=open_book, trades=trades,
        lots=[{k: v for k, v in seen(item).items() if k != "seems"} | {"index": i, "uses": use, "once": item["name"] in UNIQUE} for i, (item, use) in enumerate(zip(record["lots"], uses))],
        purse=dict(money=_taels(money), **{k: [pools[k] + purse.get(k, 0), pools[k]] for k in pools},
                   more=[_signed(f"{abs(by)} maximum HP, {words}", by) for by, words in body]
                   + [_count(k, purse[k]) + " spent" * (k == "life") for k in WORDS if k not in pools and purse.get(k, 0) > 0]),
        news=record.get("news", []), table=_table() if open_book else None,
        ladders={trade: _ladder(trade) for trade in trades}, seeds=[dict(row, name=name) for name, row in MATERIALS.items() if row["step"] == 1 and row["kind"] == "plant"],
        materials=[dict(row, name=name) for name, row in MATERIALS.items()] if open_book else [], **views,
    )  # fmt: skip


def offers(record, sheet, trade, place, *, open_book):
    """What each Lot on the shelf would do in one place of a trade."""
    return TRADES[trade].offers(record, _sheet(record, sheet, trade), place, **({} if trade == "harvest" else {"open_book": open_book}))


# An act, and what it changes ---------------------------------------------------------------------


def _bill(trade, name, out, hp_max, me, money, pill):
    """Any trade's receipt as changes of the character: below zero is paid or lost."""
    if trade == "harvest":
        pay, earn, harm = (out.get(k, {}) for k in ("pay", "earn", "harm"))
        life = -pay.get("life", 0)
        cc = 100 * (earn.get("gt", 0) - pay.get("gt", 0)) - 10 * pay.get("st", 0)
        cp = earn.get("cp", 0) - pay.get("cp", 0)
        hp = int(earn.get("hp_share", 0) * hp_max) - harm.get("damage", 0)
        tired = harm.get("exhaustion", 0) + sum(e.get("exhaustion", 0) for e in out.get("events", ()))
        more = {k: earn.get(k, 0) for k in ("ap", "favour", "inspiration")}
    elif trade == "alchemy":
        unit = {"GT": 100, "ST": 10}.get(out.get("currency"), 0)
        cc = -100 * out.get("gt", 0) + 100 * out.get("royalties", {}).get("GT", 0) + 10 * out.get("royalties", {}).get("ST", 0)
        cc += money / 10 * sum(out.get("bets", ()))
        if name == "sell":
            cc += unit * (out.get("advance", out["price"]) - out.get("gambler", 0))
        elif name in PAYS:
            cc -= unit * out.get("price", 0)
        if out.get("fee"):
            cc -= out["fee"] * {"GT": 100, "ST": 10}[out["pill"]["currency"]]
        cp, life, tired = out.get("restore_cp", 0) - out.get("cp", 0), -out.get("years_lost", 0), 0
        hp = out.get("hp", 0) - max(0, sum(out.get("backlash", ())) - out.get("less", 0))
        if name == "tame":
            hp -= sum(out.get("damage", ()))
        hp -= out.get("burst", {}).get("damage", 0)
        if out.get("bearer") == "you":
            hp -= sum(bolt["damage"] for bolt in out["bolts"])
        if name == "eat":
            hp -= sum(out.get("fire", ()))
        if name == "eat" and "amount" in out and not pill["mistake"] and pill["road"] not in ("Wakes", "Turns"):
            hp += out["amount"] * {"Mends": 1, "Kills": -1}.get(pill["virtue"], 0)
            cp += out["amount"] * (pill["virtue"] == "Opens")
        more = dict(ap=0 if name in ("give", "poison") else out.get("ap", 0))
    else:
        cc, cp, life, tired = 100 * out.get("gt", 0), 0, -out.get("years_lost", 0), 0
        hp = sum(row.get("healing", 0) - row.get("damage", 0) for row in out.get("party", ()) if row["name"] == me)
        more = dict(lss=out.get("lss", 0), ap=out.get("ap", {}).get(me, 0))
    return dict(cc=round(cc), cp=cp, hp=hp, life=life, exhaustion=tired, **more)


def _signed(words, by):
    return ("+" if by > 0 else "−") + words


def _settle(record, sheet, money, change):
    """Write the changes into the purse. Nobody pays with what they do not have."""
    purse, pools = record.setdefault("purse", {}), _pools(record, sheet)
    if change.get("cc", 0) < 0 and money + change["cc"] < 0:
        raise ValueError(f"That costs {_taels(-change['cc'])}, and you have {_taels(money)}.")
    if change.get("lss", 0) < 0 and purse.get("lss", 0) + change["lss"] < 0:
        raise ValueError(f"That costs {-change['lss']:,} LSS, and you have {purse.get('lss', 0):,}.")
    if change.get("cp", 0) < 0 and pools["cp"] + purse.get("cp", 0) + change["cp"] < 0:
        raise ValueError(f"That takes {-change['cp']} CP, and you have {pools['cp'] + purse.get('cp', 0)}.")
    for key, by in change.items():
        if key == "life":
            purse[key] = purse.get(key, 0) - by
        elif key in pools:
            purse[key] = max(-pools[key], min(0, purse.get(key, 0) + by))
        else:
            purse[key] = purse.get(key, 0) + by
    told = [dict(words=_signed(_taels(abs(change["cc"])), change["cc"]), good=change["cc"] > 0)] if change.get("cc") else []
    return told + [dict(words=_signed(_count(k, abs(change[k])), change[k]), good=(change[k] > 0) != (k == "exhaustion")) for k in WORDS if change.get(k)]  # fmt: skip


def _pass(record, sheet, dice, days, trades):
    """The same days go by in these trades. Gives back their receipts."""
    outs = []
    for trade in trades:
        if not days or not _opened(record, trade):
            continue
        run = TRADES[trade].ACTS["advance"]
        out = run(record, _sheet(record, sheet, trade), dice, days=days)
        outs.append((trade, "advance", out))
        if trade == "harvest":
            if not out["done"]:
                raise ValueError(out["message"])
            if out["left"]:  # it ripened while you were at other work
                outs.append((trade, "advance", run(record, _sheet(record, sheet, trade), dice, days=out["left"], away=True)))
    return outs


def _rest(record, sheet, dice, long, choice):
    outs = []
    for trade in owned(sheet):
        if _opened(record, trade):
            how = dict(choice, kind="long" if long else "short") if trade == "harvest" else dict(long=long)
            outs.append((trade, "rest", TRADES[trade].ACTS["rest"](record, _sheet(record, sheet, trade), dice, **how)))
    if long:
        purse = record.setdefault("purse", {})
        eased = all(out.get("removes_exhaustion", True) for _, _, out in outs)
        purse.update(hp=0, cp=0, exhaustion=max(0, purse.get("exhaustion", 0) - eased))
    return outs


def _texts(outs):
    """What happened beside the acts themselves."""
    return [event["text"] if isinstance(event, dict) else event for _, _, out in outs for event in out.get("events", ())]


def _against(foe):
    who = foe.get("name") or (f"somebody who stands up for the {foe['enemy_of']}" if foe.get("enemy_of") else "a beast" if foe.get("beast") else "somebody")
    return f"It comes to a fight with {who}: {foe['count']} of level {foe['level']}." if foe["count"] > 1 else f"It comes to a fight with {who} of level {foe['level']}."


def act(record, sheet, money, trade, name, choice, *, given=False, dice=roll):
    """Do one thing and settle it. ``trade`` is None for what concerns all three: rest, time, give, and the pages that are
    ready every ``morning``. ``given``: somebody at the table hands it out. Raises ValueError, in words for the player,
    when it can't be done; the caller then keeps the record as it was."""
    if not given and not choice.get("bought") and not choice.get("paid") and (name in GIVEN.get(trade, ()) or (name, "step" in choice or "stakes" in choice) in (("enter", True), ("squares", True))):
        raise ValueError("Somebody at the table has to give you that.")
    record.pop("news", None)
    pill = copy.deepcopy(record["alchemy"]["pills"][choice["pill"]]) if (trade, name) == ("alchemy", "eat") else None
    change, out, most = {}, {}, _pools(record, sheet)["hp"]
    if trade and name != "rest":
        before = record.get(trade, {}).get("day", 0)
        if (trade, name) == ("formations", "enter"):
            choice = dict(choice, party=[_walker(record, sheet)])
        if (trade, name) == ("formations", "squares") and "stakes" in choice:  # somebody who sees as much as you do
            choice = dict(choice, opponent=sheet, opponent_rank=formations.rank(record["formations"]))
        out = TRADES[trade].ACTS[name](record, _sheet(record, sheet, trade), dice, **choice)
        if out.get("done") is False:
            raise ValueError(out["message"])
        outs = [(trade, name, out)]
        if trade == "alchemy" and name in TAKES_TIME:
            outs.append((trade, "advance", TRADES[trade].ACTS["advance"](record, sheet, dice, days=out.get("days", 0), hours=out.get("hours", 0))))
        days = record.get(trade, {}).get("day", 0) - before
        outs += _pass(record, sheet, dice, days, [other for other in owned(sheet) if other != trade])
        message = out["message"]
    elif name == "time":
        days, trades = choice["days"], owned(sheet)
        outs = []
        if "harvest" in trades:  # a plant that ripens calls you back
            out = harvest.ACTS["advance"](record, _sheet(record, sheet, "harvest"), dice, days=days)
            if not out["done"]:
                raise ValueError(out["message"])
            days, outs = out["days"], [("harvest", "advance", out)]
        outs += _pass(record, sheet, dice, days, [other for other in trades if other != "harvest"])
        message = f"{days} day{'s go' if days != 1 else ' goes'} by." + (" You are called back: something is ripening." if out.get("left") else "")
    elif name == "rest":
        days, long = 0, choice.pop("long", False)
        outs = _rest(record, sheet, dice, long, choice)
        message = " ".join(dict.fromkeys(said for _, _, out in outs for said in re.split(r"(?<=\.) ", out["message"]))) or ("You sleep." if long else "You rest for an hour.")
    elif name == "morning":
        outs, days, message = [], 0, "In the morning these will be on your belt." if choice["pages"] else "You keep your belt empty in the morning."
        record["alchemy"]["morning"] = choice["pages"]
    else:
        outs, days, message = [], 0, "It lies on your shelf."
        if "gt" in choice:
            change["cc"], message = 100 * choice["gt"], "It is in your purse."
        else:
            record["lots"] += [lot(dict(MATERIALS[choice["name"]], name=choice["name"]), choice.get("quality", "Normal")) for _ in range(choice.get("count", 1))]
    now = _pools(record, sheet)["hp"]
    for row in outs:
        for key, by in _bill(*row, now, _name(sheet), money, pill).items():
            change[key] = change.get(key, 0) + by
    for key, mark in (("used_up", "used up"), ("fulfilled", "yours")):
        if key in out:
            record.setdefault("unique", {})[out[key]] = mark
    if now != most and name != "rest":  # the HP you have now stay, as far as there is room for them
        purse = record.setdefault("purse", {})
        purse["hp"] = min(0, purse.get("hp", 0) + most - now)
    changes = _settle(record, sheet, money, change)
    if now != most:
        changes.append(dict(words=_signed(f"{abs(now - most)} maximum HP", now - most), good=now > most))
    told = dict(message=message, events=_texts(outs), days=days, changes=changes, gained=[seen(item) for item in out.get("gained", ())])
    if "total" in out and "secret" not in out and name != "read":  # nobody sees the die of a reading
        dice = out["rolls"] if "rolls" in out else [out["die"]]
        told["roll"] = dict({k: out[k] for k in ("total", "dc") if k in out}, die=" and ".join(map(str, dice)))
    if out.get("encounter"):
        told["encounter"] = _against(out["encounter"])
    return json.loads(json.dumps(told))


def _walker(record, sheet):
    """The character as the one who walks into an array alone."""
    hp = _pools(record, sheet)["hp"]
    return dict(name=_name(sheet), hp=hp + record.get("purse", {}).get("hp", 0), maximum_hp=hp,
                **{row["ability"].lower(): row["modifier"] for row in sheet["ability_scores_and_statistics"]["abilities"]})  # fmt: skip


# Fights at the table -----------------------------------------------------------------------------


def rest_before_fight(combat, sides):
    """A fresh fight at the table: everybody in it has slept. ``sides``: the characters by team."""
    items = OwnerItemStore(combat.userdata_root / "owner_items")
    for project_id in (one for side in sides for one in side):
        if any(row["kind"] == "trades" for row in items.items(project_id)):
            sheet = combat._factory_owner_sheet(project_id)
            items.change(project_id, lambda record: record.update(
                news=[*after_fight(combat, record, sheet), *_texts(_rest(record, sheet, roll, True, {}))]))  # fmt: skip


def note_fight(combat, sides, match_id):
    """An array master has to know later who stood beside them, and whether they won."""
    items = OwnerItemStore(combat.userdata_root / "owner_items")
    for team, side in zip(("team:factory", "team:opponents"), sides):
        for project_id in side:
            if any("day" in row["record"].get("formations", {}) for row in items.items(project_id) if row["kind"] == "trades"):
                people = [_name(combat._factory_owner_sheet(other)) for other in side if other != project_id]
                items.change(project_id, lambda record: record.update(fight=dict(match=match_id, team=team, people=people)))


def after_fight(combat, record, sheet):
    """If the last fight is over, the array master learns from it. Gives back what there is to tell."""
    if "fight" not in record:
        return []
    path = combat._match_dir(record["fight"]["match"]) / "Manifest.json"
    result = json.loads(path.read_text())["terminal_result"] if path.exists() else {}
    if result is None:  # still being fought
        return []
    fight = record.pop("fight")
    return [formations.victory(record, sheet, roll, people=fight["people"], won=result["winning_team_id"] == fight["team"])["message"]] if result else []
