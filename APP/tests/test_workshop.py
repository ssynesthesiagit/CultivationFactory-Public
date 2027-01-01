"""The Workshop: what an act costs reaches the purse, what nobody has found out stays hidden, and the page draws it all."""

import copy
import json
import subprocess
from pathlib import Path

import pytest

from combat.trades import alchemy, formations, workshop
from combat.trades.harvest_taking import MATERIALS, lot

ROOT = Path(__file__).resolve().parents[1]


def someone():
    """An array master, alchemist and gatherer of level 12 with a few Lots, a furnace, flags and a fire."""
    sheet = dict(
        identity=dict(display_name="Mei", name="Mei", cultivation_level=12, proficiency_bonus=4, key_ability="INT"),
        ability_scores_and_statistics=dict(
            abilities=[dict(ability=a, score=14, modifier=2) for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            hit_points=dict(maximum=90),
            primary_resource=dict(name="Qi", maximum=30),
        ),
        aspects_and_talents=dict(aspect_record_ids=[f"tianxia.aspect.{a}" for a in workshop.ASPECTS.values()], learned_talent_record_ids=[]),
    )
    plants = [name for name, row in MATERIALS.items() if row["step"] <= 2]
    record = {"lots": [lot(dict(MATERIALS[name], name=name), "Normal") for name in plants[:8]]}
    alchemy.furnace(record, sheet, workshop.roll, step=2)
    alchemy._state(record, sheet)["fires"].append(dict(name="Snow That Burns", stage=1, kept=[], hungry=0, fed=0, out=0, eats="Stills"))
    formations.kit(record, sheet, workshop.roll, name="The Cord", kind="flags", phase="Fire", virtue="Kills")
    return record, sheet


def cooked(record, sheet, seats):
    """A pill, cooked from the shelf through the same acts as the page sends."""
    high = lambda n, sides: [max(1, sides - 1)] * n  # noqa: E731
    for name, choice in (("fire", dict(seats=seats, flame=0)), ("assistant", {}), ("lid", dict(lift=True)), ("last", dict(want=1))):
        workshop.act(record, sheet, 0, "alchemy", name, choice, dice=high)


def test_an_act_is_settled_for_whom_it_concerns():
    # Money, HP and time of all three trades go through here: one wrong sign or payer spoils a character for good.
    record, sheet = someone()
    sold = workshop.act(record, sheet, 0, "harvest", "sell", {"index": 0})
    assert record["purse"]["cc"] > 0 and sold["changes"] == [dict(words="+" + workshop._taels(record["purse"]["cc"]), good=True)]
    with pytest.raises(ValueError, match="you have 0 GT"):
        workshop._settle(record, sheet, 0, dict(cc=-500))
    with pytest.raises(ValueError, match="Somebody at the table"):
        workshop.act(record, sheet, 0, None, "give", {"gt": 100})

    cooked(record, sheet, [3, 2, 1, 4])
    record["alchemy"]["pills"][0]["lean"] = 2  # a hot one: it burns whoever eats it
    eaten = copy.deepcopy(record)
    workshop.act(record, sheet, 0, "alchemy", "give", {"pill": 0})
    assert not record["purse"].get("hp")
    workshop.act(eaten, sheet, 0, "alchemy", "eat", {"pill": 0})
    assert eaten["purse"]["hp"] < 0
    workshop.act(eaten, sheet, 0, None, "rest", {"long": True}, given=True)
    assert eaten["purse"]["hp"] == 0


def test_lost_maximum_hp_is_lost_in_the_workshop_and_in_a_fight():
    # Both read it from the same record: a price that only one of them takes is no price.
    from tests import athletics_sweep_support as s

    record, sheet = someone()
    fighter = s._sheet("tianxia.aspect.alchemy", [], s.BOW_KIT, cl=12, dc=17)

    def most():
        b = s.compile_character(fighter, actor_id=s.ME, owner_items=[dict(kind="trades", item_uid="trades", name="Trades", record=record)])
        return s._me(s._engine(b)).maximum_hp

    plain = most()
    workshop.act(record, sheet, 0, "harvest", "find", {"name": "Smiling aconite"}, given=True)
    record["harvest"]["source"].update(nature="Person", prices=[3])
    paid = workshop.act(record, sheet, 0, "harvest", "pay", {"price": 0})
    assert paid["changes"] == [dict(words="−22 maximum HP", good=False)] and most() == plain - int(plain / 4)
    purse = workshop.page(record, sheet, 0, open_book=False)["purse"]
    assert purse["hp"] == [68, 68] and purse["more"] == ["−22 maximum HP, for 7 more days"]
    workshop.act(record, sheet, 0, None, "time", {"days": 7}, given=True)
    assert workshop.page(record, sheet, 0, open_book=False)["purse"]["hp"] == [68, 90] and most() == plain

    # What a flag asks for on the third night: blood until the next level, or a year.
    for ask, want in ((1, dict(hp=-8, life=0)), (3, dict(hp=0, life=1))):
        fed = copy.deepcopy(record)
        fed["formations"]["feeding"] = dict(flag="0", lot=dict(fed["lots"][0], step=2), night=2, log=[], ask=ask)
        workshop.act(fed, sheet, 0, "formations", "feed", {"action": "pay"}, dice=lambda n, sides: [sides] * n)
        assert workshop._pools(fed, sheet)["hp"] == 90 + want["hp"] and fed["purse"].get("life", 0) == want["life"]


def test_what_is_not_found_stays_hidden():
    # The page prints what it gets: a value that slips through tells a player the secret.
    record, sheet = someone()
    page = workshop.page(record, sheet, 0, open_book=False)
    found = page["alchemy"]["found"]
    hidden = [*found["lords"].values(), *found["roads"].values(), *(cell for row in found["mistakes"].values() for cell in row.values())]
    assert hidden and all(cell == {"known": False} for cell in hidden + page["formations"]["array"]["crossings"])
    assert page["table"] is None and page["materials"] == []
    assert all(cell["known"] for cell in workshop.page(record, sheet, 0, open_book=True)["alchemy"]["found"]["lords"].values())


DRAW = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
class Element {
  constructor(tag) { Object.assign(this, {tag, children: [], attributes: {}, dataset: {}, style: {setProperty() {}}}); }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  addEventListener() {}
  append(...kids) { this.children.push(...kids); }
  set innerHTML(html) { this.html = html; }
  get textContent() { return this.children.map(kid => kid.textContent ?? String(kid)).join(' '); }
}
globalThis.document = {createElement: tag => new Element(tag), getElementById: () => null};
globalThis.location = {hostname: '127.0.0.1', search: ''};
const [{draw}, {S, begin}] = [await import(process.argv[1]), await import(process.argv[2])];
for (const view of JSON.parse(readFileSync(0))) {
  begin('', view, () => {});
  for (const [tab, parts] of Object.entries({shelf: ['lots', 'herbal'], harvest: ['ground', 'taking', 'far'],
      alchemy: ['stove', 'pills', 'fires', 'book', 'pairs'], formations: ['gates', 'diagrams', 'world']})) {
    for (const part of parts) for (const ladder of [false, tab !== 'shelf']) {
      Object.assign(S, {tab, ladder, drawer: Boolean(view.table), part: {...S.part, [tab]: part}});
      const text = draw().textContent;
      assert(text.includes(view.name) && !/undefined|NaN|\\[object/.test(text), `${tab} ${part}: ${text.match(/.{60}(undefined|NaN|\\[object).{20}/)}`);
    }
  }
}
"""


def test_the_page_draws_every_tab_from_a_real_view():
    # Server and page are written apart: a renamed field would leave a blank page or "undefined" on it.
    record, sheet = someone()
    fresh = workshop.page(record, sheet, 0, open_book=False)
    cooked(record, sheet, [3, 2, 1, 4])
    workshop.act(record, sheet, 0, "harvest", "find", {"name": "Smiling aconite"}, given=True)
    views = [fresh, workshop.page(record, sheet, 12345, open_book=True)]
    files = [(ROOT / "static/tabletop" / name).as_uri() for name in ("workshop.js", "workshop-parts.js")]
    subprocess.run(["node", "--input-type=module", "-e", DRAW, *files], input=json.dumps(views), text=True, check=True, timeout=60)


def test_a_furnace_that_bursts_burns_the_cook_and_leaves_the_stove_usable():
    record, sheet = someone()
    low = lambda n, sides: [1] * n  # noqa: E731
    for name, choice in (("fire", dict(seats=[3, 2, 1, 4], flame=0)), ("assistant", {}), ("lid", dict(lift=True))):
        workshop.act(record, sheet, 0, "alchemy", name, choice, dice=low)
    record["alchemy"]["furnace"]["cracks"] = alchemy._bears(record["alchemy"], sheet)
    told = workshop.act(record, sheet, 0, "alchemy", "last", dict(want=1), dice=low)
    assert record["alchemy"]["furnace"] is None and record["purse"]["hp"] < 0
    assert any("HP" in row["words"] for row in told["changes"])
    workshop.page(record, sheet, 0, open_book=False)
    record["alchemy"]["stove"] = [*record["lots"][1:4], None]
    assert any(row["fits"] for row in workshop.offers(record, sheet, "alchemy", "seat:3", open_book=False))
