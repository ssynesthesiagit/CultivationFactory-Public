"""Hunt 79 (MMX61 review fix 2): False Obstruction's table menu must show the price it really charges.

The earlier fix (85cf9b3e) corrected the option labels from a bare "(1 CP)" to the real price, but
only proved it by reading the compiled action catalogue. That cannot see the two ways this goes
wrong at the table: a menu that advertises one price while the executor charges another, and an
executor that charges the augment twice.

So these tests drive the real thing. A character builds False Obstruction, the table shows its menu,
the player picks each option through ``TabletopService.act``, and a *second* service reads the stored
fight back. Each option is checked twice: the price the menu printed against the number of Qi that
actually left the character.

The charge itself is correct and these tests exist to keep it that way. The printed text is

    Cost: 1 CP                                    <- the ability
    Augment 1 CP: The area becomes Heavily Obscured ...   <- one more, on top

so 1 CP plain and 2 CP for either augment.
"""

from __future__ import annotations

import re

import pytest

from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.menu_identity import action_group
from tests.placement_support import place
from tests.test_auto_martial import SPEAR_KIT

FALSE_OBSTRUCTION = "TAL_ILLUSION_FALSE_OBSTRUCTION"
QI = "resource:core.qi"

# Options are picked by their compiled source id, never by display label. The compiler numbers a
# "Choose one" ability's options in printed order (factory_compiler: action_id + "#opt{index}"), so
# #opt0/#opt1/#opt2 are Lightly/Heavily Obscured/Muffled. Ids are identical on the public copy, while
# the augmented display labels are not: at 8+ words the export scrambles them as prose (tools/
# public_test_prose.py), which left no group carrying the printed label to pick. The price is still
# read off the menu's own label below, so the check stays as strong on both copies.
PLAIN = f"{FALSE_OBSTRUCTION}#opt0"
HEAVY = f"{FALSE_OBSTRUCTION}#opt1"
MUFFLED = f"{FALSE_OBSTRUCTION}#opt2"

# (the source id that picks the option out of the menu, the total the printed rules charge)
OPTIONS = [(PLAIN, 1), (HEAVY, 2), (MUFFLED, 2)]


PLAYER, CASTER, ALLY = ("actor:factory.h8-" + name for name in ("player", "caster", "ally"))
LAMP = "tianxia.talent.life.soul_lamp_continuity"


def fight(tmp_path, player_talents, *, ally_talents=(), caster_talents=(), seed="H5-TURN-START"):
    ids = [PLAYER, CASTER, ALLY]
    docs = [sheet(list(talents), cl=15, dc=20) for talents in (player_talents, caster_talents, ally_talents)]
    for doc, name in zip(docs, ("H8 Player", "H8 Caster", "H8 Ally")):
        doc["identity"]["display_name"] = name
    if LAMP in ally_talents:
        docs[2]["ability_scores_and_statistics"]["hit_points"]["maximum"] = 1
        docs[1] = sheet(list(caster_talents), cl=15, dc=20, kit=SPEAR_KIT)
        docs[1]["identity"]["display_name"] = "H8 Caster"
    bundles = [compile_character(doc, actor_id=aid, reaction_plan={"ask": True} if aid != CASTER else None)
               for doc, aid in zip(docs, ids)]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, ids, {aid: "team:opponents" if aid == CASTER else "team:factory" for aid in ids},
        {PLAYER: {"x": 3, "y": 6}, CASTER: {"x": 4, "y": 6}, ALLY: {"x": 3, "y": 5}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [PLAYER, ALLY], [CASTER],
        control_modes={aid: "MANUAL" for aid in ids}, match_seed=seed,
        display_name="Hunt8 regression", maximum_rounds=20)["match_id"]
    return combat, table, mid


def send(table, mid, state, cid=None, answers=(), *, auto=False):
    if auto:
        return table.auto_step(mid, state["last_sequence"], list(answers))
    menu = state["menu"]
    return table.act(mid, cid or menu["end_turn"], menu["decision_id"], menu["state_version"],
                     state["last_sequence"], list(answers))


def _menu(tmp_path):
    """The player's own menu, with False Obstruction in it."""
    combat, table, mid = fight(tmp_path, [FALSE_OBSTRUCTION])
    state = table.state(mid)
    for _ in range(6):
        if state["menu"]["actor_id"] == PLAYER:
            break
        state = send(table, mid, state)["state"]
    assert state["menu"]["actor_id"] == PLAYER, state["menu"]["actor_id"]
    return combat, table, mid, state


def _qi(tmp_path, mid):
    """Qi as a second service reads it back off disk, not the one that just played the turn."""
    return CombatService(ROOT, tmp_path)._load_session(mid).engine.state.actors[PLAYER].resources[QI]


def _advertised(label):
    """The total the menu's own label states, or None when it states no surcharge.

    An augmented option prints its whole price in the label ("... (1 extra CP, 2 CP in total)"). The
    plain option prints no price there at all -- it has no surcharge, and its "Cost: 1 CP" is in the
    option's own description -- so None means "the base price, and nothing added on top".
    """
    stated = re.findall(r"(\d+)\s*CP(?:\s+in total)?", label)
    return int(stated[-1]) if stated else None


def _take(table, mid, state, source):
    """Pick one False Obstruction option by source id and commit it; return (state, menu label).

    False Obstruction places a 10-foot cube, so since the lazy placement
    menus (0b7a87b0) its menu row is a square picker: committing it pauses
    for the square choice, which has no Pass. Declining that prompt is
    refused ("Choose a legal square...") before any CP is charged, so
    answer it through the shared placement helper and decline only any
    other prompt, as this helper did when the row carried its square.
    """
    group = action_group(state["menu"], source)

    def _other(prompt):
        # Decline any other prompt that allows it; answer a required one (allow_decline is
        # False) with its first offered option instead of declining it.
        answer = {**prompt["context"], "selection": "DECLINE"}
        if prompt.get("choice") and not prompt["choice"].get("allow_decline"):
            answer.update(selection="USE", option_ids=[prompt["choice"]["options"][0]["id"]])
        return answer

    result = place(table, mid, state, group["options"][0]["candidate_id"], other=_other)
    assert result["status"] == "COMMITTED", result
    return result["state"], group["label"]


def test_every_option_in_the_menu_prices_itself_honestly(tmp_path):
    """No option may advertise a bare "N CP" while charging the base on top of it.

    Checked over every False Obstruction option the menu offers, so a new option with a surcharge is
    covered too, and against the cost the table's own action row carries.
    """
    _combat, _table, _mid, state = _menu(tmp_path)
    # Count the options by compiled id, not label: ids stay whole on the public copy, labels scramble.
    groups = [g for g in state["menu"]["actions"] if f"{FALSE_OBSTRUCTION}#opt" in g["source_definition_id"]]
    assert len(groups) == len(OPTIONS), [g["source_definition_id"] for g in groups]
    for source, charged in OPTIONS:
        group = action_group(state["menu"], source)
        label = group["label"]  # the price the menu itself prints
        for option in group["options"]:  # every destination for this option
            assert option["label"].startswith(label), (label, option["label"])
        advertised = _advertised(label)
        if advertised is None:
            # No surcharge named means the player pays the printed base and nothing on top of it.
            assert charged == 1, f"{label!r} states no price but costs {charged} CP"
        else:
            assert advertised == charged, f"{label!r} states {advertised} CP but costs {charged}"


@pytest.mark.parametrize("source,charged", OPTIONS, ids=["plain", "heavily-obscured", "muffled"])
def test_the_table_charges_exactly_the_price_the_menu_prints(tmp_path, source, charged):
    """Play the option, reload the stored fight, and count the Qi that actually left."""
    combat, table, mid, state = _menu(tmp_path)
    before = _qi(tmp_path, mid)
    _state, label = _take(table, mid, state, source)
    assert _qi(tmp_path, mid) == before - charged, (
        f"{label!r} advertised {_advertised(label)} CP and cost {before - _qi(tmp_path, mid)}")
    # Charged once, and only for what the menu printed. The base CP and the augmenting CP are two
    # separate spends of 1; a third, or a total of 3, is the augment being charged twice.
    spent = [e for e in combat._load_session(mid).engine.events
             if e.event_type == "RESOURCE_SPENT" and e.actor_id == PLAYER]
    assert sum(int(e.payload["amount"]) for e in spent) == charged, [e.payload for e in spent]
    assert all(int(e.payload["amount"]) == 1 for e in spent), [e.payload for e in spent]


def test_the_plain_option_is_not_made_to_cost_more_than_it_prints(tmp_path):
    """Guard against over-correcting: a label fix must not quietly start charging the augment twice."""
    combat, table, mid, state = _menu(tmp_path)
    before = _qi(tmp_path, mid)
    _state, _label = _take(table, mid, state, PLAIN)
    assert _qi(tmp_path, mid) == before - 1
    assert combat._load_session(mid).mechanical.replay()["status"] == "PASS"
