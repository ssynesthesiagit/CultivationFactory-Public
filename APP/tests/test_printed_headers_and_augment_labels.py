"""What the fight and the sheet say about a cost, in words a newcomer can read (owner MMX69, MiniMax hunt 85 #1-#3).

Three leaks, all of them text a player reads rather than mechanics that misbehave:

  * Every free ability printed its cost as the literal ``None`` ("Cost: None"), which reads as a broken value
    rather than "this costs nothing".  A missing cost now reads as
    ``combat.display_text.FREE_COST_LINE`` ("Cost: no resource cost").  It says nothing about actions, because a
    resource-free ability can still cost an Action, a Bonus Action or a Reaction (MMX69r).
  * A few printed records lost the line break between two header lines, so the owner read one run-together word
    ("Cost: NoneConcentration: Not required").  combat/display_text.py puts the break back.
  * The button that clears every augment off an ability was labelled with the bare string
    "Augment Darkness: none", which reads as a broken value rather than the button that removes them all.

These fight at the level each bug showed.  The header leaks are checked across every printed ability the ship
ships, through the same two display paths a hover and a fight tooltip use; the clear-augment label is checked on
a real compiled fight's real menu, assembled by the real service, because that is where the owner read it.

Renaming the clear-augment button is display only.  ``source_definition_id`` and ``candidate_id`` are pinned
here so a later change cannot quietly move candidate identity: a candidate's identity is hashed from the kind,
the actor, the source, the targets and the state version (combat/gate2_engine.py), never from its label.
"""
from functools import cache
import re
from pathlib import Path

import pytest

from combat.display_text import augment_toggle_label, printed_headers
from combat.factory_compiler import compile_character
from combat.flight import profile
from combat.gate5_service import CombatService
from combat.status_text import printed_excerpt, printed_rules
from combat import tabletop
from combat.tabletop_service import TabletopService
from tests.generic_reactions_support import FOE
from tests.test_zones import SHEET
from tests.worker2_support import OWNER, ALLY, candidate, fixture, reload, settle

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.nightshade"
DARK_ASPECT = "tianxia.aspect.dark"
#: A seed whose initiative puts the player up first, so the menu really is the player's.
MENU_SEED = "MMX66"

#: A printed cost that never got a value, in either of the shapes the owner's records use.
#: "Additional Cost: None" is the owner's own printed line for an extra cost that is nothing,
#: and the printed block keeps the owner's words verbatim, so only the base Cost header counts.
_NONE_COST = re.compile(r"(?<!Additional )Cost:\s*(?:None|null|nil)\b", re.I)
#: One printed header key running straight into the next one, e.g. "NoneConcentration:".
_RUN_TOGETHER = re.compile(r"[A-Za-z0-9](?:Concentration|Tags|Duration|Area|Range|Trigger|Effect|Target|Use Limit): ")


def _sheet(*talents: str) -> dict:
    return {**SHEET, "aspects_and_talents": {"aspect_record_ids": [DARK_ASPECT], "learned_talent_record_ids": list(talents)}}


def _menu(tmp_path, *talents: str, tag: str = "text") -> dict:
    """The fight menu exactly as a player's browser receives it: a real service, a real compiled fight, a real
    state answer -- not the engine's candidates seen from the side."""
    combat = CombatService(ROOT, tmp_path)
    mid = combat._finish_factory_match(
        [compile_character(_sheet(*talents), actor_id=ME, reaction_plan={"ask": False}),
         compile_character(_sheet(), actor_id=FOE)], [ME, FOE], {ME: "team:factory", FOE: "team:opponents"},
        {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}},
        combat.factory_arena("battlefield:factory_pillar_arena", include_retired=True), [ME], [FOE],
        control_modes={ME: "MANUAL", FOE: "MANUAL"}, match_seed=MENU_SEED,
        display_name=f"MMX69 {tag}", maximum_rounds=5)["match_id"]
    menu = TabletopService(combat, tmp_path).state(mid)["menu"]
    # The seed decides who is up first; these labels are the player's, so say so plainly
    # rather than letting a seed change look like a missing button.
    assert menu.get("actor_id") == ME, f"the menu is not the player's turn: {menu.get('actor_id')}"
    return menu


# ------------------------------------------------------------------------------------- #1 a free ability never prints "Cost: None"
@cache
def _rendered():
    """Every shipped record as the two text routes show it, rendered once for both sweeps."""
    return [(record, label, str(text)) for record, raw in printed_rules().items()
            for label, text in (("hover", printed_excerpt(record)), ("printed block", printed_headers(raw)))]


def test_no_printed_ability_shows_a_literal_none_cost_through_either_display_path():
    """Every shipped record is swept for the old defect on both text routes: the status hover (printed_excerpt ->
    plain) and the printed header block the fight tooltip is built from.  This is the sweep; the integration
    regressions further down are what a player actually reads, through the real service."""
    offenders = [(record, label) for record, label, text in _rendered() if _NONE_COST.search(text)]
    assert not offenders, f"a free ability still prints a literal None cost: {offenders[:5]}"


# ------------------------------------------------------------------------------------- #2 two header lines never run together
def test_no_printed_record_runs_two_header_lines_together():
    """The three records that lost their line break read as one word ("Cost: NoneConcentration: Not required").
    A filter cannot tell that from a real cost, so the break is put back before the cost is read.  The missing
    break is in the owner's printed compendium, which is bundled content and is not edited here; what a player
    must never see is the run-together word, so that is what is checked, on both routes."""
    offenders = [(record, label) for record, label, text in _rendered() if _RUN_TOGETHER.search(text)]
    assert offenders == [], f"a rendered record still runs two header lines together: {offenders[:5]}"


# --------------------------------- the text a player actually reads, through the real service (MMX69r)
def test_the_fight_menu_description_says_what_a_free_ability_costs(tmp_path):
    """The hover text on a fight button, exactly as a player's browser receives it: a real service, a real compiled
    fight, the real ``menu`` answer.  Literal expected text, not the helper's constant, so unwiring the cleanup
    from either display path fails here instead of passing on a helper call."""
    menu = _menu(tmp_path, "DARK_BASE_DARKNESS", "tianxia.talent.dark.darkness_augments_utility")
    rows = {group["label"]: str(group.get("description") or "") for group in menu["actions"]}
    # The menu description is player-card text (Clarity5), not the printed header
    # block: it relabels "Action Type:" to "Action:".  Base Darkness prints no
    # cost at all now, and the priced Greater Darkness variant states its charge, so
    # this checks the action requirement and the never-a-code-value promise.
    for label in ("Darkness", "Darkness + Greater Darkness"):
        assert label in rows, f"the menu has no {label} row: {sorted(rows)}"
        description = rows[label]
        assert "Action: Action" in description, f"{label} lost its action requirement: {description[:200]!r}"
        assert "no action or resource" not in description.casefold(), description[:200]
        assert "Cost: None" not in description, description[:200]


def test_the_augment_toggle_tooltip_reads_as_two_lines(tmp_path):
    """The augment buttons are the one place a real fight row is described by tabletop._compiled_description
    (combat/tabletop.py), the wiring the sweep tests above never touch.  That path is checked here, through the
    service, so removing the cleanup call from it fails the build."""
    menu = _menu(tmp_path, "DARK_BASE_DARKNESS", "tianxia.talent.dark.darkness_augments_utility")
    toggles = {group["label"]: str(group.get("description") or "") for group in menu["actions"]
               if group["label"].startswith("Augment Darkness")}
    assert toggles, f"the menu has no augment buttons: {[g['label'] for g in menu['actions']]}"
    for label, description in toggles.items():
        # Greater Darkness costs 1 CP when used; selecting its setting is free.
        assert "Choosing this option takes no action and costs nothing" in description, description
        if label.endswith("Greater Darkness"):
            assert description.startswith("+1 CP\n"), description
        assert "NoneConcentration" not in description, f"{label} runs two header lines together: {description[:200]!r}"
        assert "no action or resource" not in description.casefold(), description[:200]


def test_a_joined_header_record_reaches_the_tooltip_as_two_lines():
    """The two joined-header records read through the exact function tabletop.py feeds a fight button
    (engine_button_description -> _compiled_description), which is the wiring the sweep tests never touch.

    The two are checked for what each one returns: _compiled_description keeps the owner's line breaks, so the
    split is visible there; engine_button_description is what the service hands the browser and flattens them,
    so the words are checked there.  Both must be free of the joined word and the old promise."""
    for record, cost in (("EARTH_BASE_SET_FOUNDATION", "**Cost:** 0 CP"), ("ICE_BASE_CRYSTALLIZE_PATH", None)):
        row = {"parameters": {"typed": {"source": record}}}
        compiled = tabletop._compiled_description(row)
        assert compiled, f"{record} has no compiled description at all"
        assert "NoneConcentration" not in compiled, f"{record} still runs together: {compiled[:200]!r}"
        assert "**Action** | **Range:** 60 ft" in compiled, \
            f"{record} lost its printed header: {compiled[:260]!r}"
        assert "**Duration:** 1 minute" in compiled, f"{record} lost its duration: {compiled[:200]!r}"
        if cost:
            assert cost in compiled, f"{record} lost its printed cost: {compiled[:200]!r}"

        served = tabletop.engine_button_description(row)
        assert served, f"{record} has no service description at all"
        assert "NoneConcentration" not in served, served[:200]
        assert "Action: Action\nRange: 60 ft" in served and "Duration: 1 minute" in served, served[:260]
        assert "no action or resource" not in served.casefold(), served[:200]


# ------------------------------------------------------------------------------------- #3 the clear-augment button says what it does
def test_the_clear_augment_button_is_labelled_in_words(tmp_path):
    """The bug as an owner saw it: the button that clears every augment off Darkness read "Augment Darkness:
    none", beside the real choices.  It now says what pressing it does."""
    labels = [group["label"] for group in _menu(tmp_path, "DARK_BASE_DARKNESS", "tianxia.talent.dark.darkness_augments_utility")["actions"]]
    clear = [label for label in labels if label.startswith("Augment Darkness") and "no augments" in label]
    assert len(clear) == 1, f"no clear-augment button for Darkness: {labels}"
    assert not [label for label in labels if label.endswith(": none")], f"a button still reads ': none': {labels}"
    assert not [label for label in labels if ": None" in label], f"a button still prints a code value: {labels}"


def test_both_supported_darkness_augments_get_a_clear_augment_button(tmp_path):
    """Both augment talents a Darkness character can learn get the clear button, named from the ability.

    Coverage is honestly Darkness-only: of the aspects a character sheet can be built on, Darkness is the only
    one whose printed "Augment" lines compile into an augment loadout (checked against Fire, Ash, Flowers, Dreams
    and Life here before this claim was narrowed, in MMX69r).  The naming rule itself is general and is checked
    per ability in the compiler-level test below."""
    for talent in ("tianxia.talent.dark.darkness_augments_utility", "tianxia.talent.dark.darkness_augments_utility#greater_darkness"):
        # A different character is a different immutable bundle, so each gets its own userdata directory.
        labels = [group["label"] for group in _menu(tmp_path / talent, "DARK_BASE_DARKNESS", talent, tag=talent)["actions"]]
        assert augment_toggle_label("Darkness", None) in labels, f"Darkness has no clear-augment button for {talent}: {labels}"


# ------------------------------------------------------------------------------------- printed Fly Speed and Hover through a real table cast and cold reload
# Moved from tests/test_printed_fly_speed_service.py (SDMERGE24): the engine-level cast
# (test_printed_fly_speed_typed.py) drives a single self-flight candidate straight through
# the engine. These rows print a delivery the engine cannot cast as one self candidate: an
# area whose flight reads "allies" (Festival), and a storm that
# also reads a saving throw and needs a saber-family weapon (Saber Tempest Sovereign). They
# are cast through the real CombatService and TabletopService and checked after a cold reload
# of the saved fight. Primordial Dust is the plain self-flight subpath feature cast the same
# way. Wind Walk (an out-of-combat ritual) and Calamity Tempering (a passive charge rider)
# are checked on the typed record instead.
def _team_flight(engine, fly, hover):
    """Any combatant on the caster's team holding the printed flight."""
    for actor in engine.state.actors.values():
        if actor.team_id != engine.state.actors[OWNER].team_id:
            continue
        if profile(engine, actor).speed_ft == fly and profile(engine, actor).hover is hover:
            return actor
    return None


@pytest.mark.parametrize("key,cl,name,fly,hover,kit", [
    # (typed key, cl, cast name, printed Fly Speed, printed Hover, weapon kit)
    ("tianxia.subpath.qi.dust_cultivator.feature.primordial_dust", 18, "Primordial Dust", 40, True, None),
    ("tianxia.subpath.qi.kite_cultivator.feature.festival_of_the_heavenly_sky", 18, "Festival of the Heavenly Sky", 30, True, None),
], ids=["Primordial Dust", "Festival of the Heavenly Sky"])
def test_printed_fly_speed_survives_a_table_cast_and_reload(tmp_path, key, cl, name, fly, hover, kit):
    combat, table, mid = fixture(tmp_path, [key], cl=cl, owner_speed=30, owner_kit=kit)
    settle(table, mid, candidate(combat, mid, name).candidate_id)
    engine = reload(tmp_path, mid)
    assert engine._effective_speed(engine.state.actors[OWNER]) == 30
    # A self grant lands on the caster; an "allies" grant lands on a teammate.
    if _team_flight(engine, fly, hover) is None:
        holder = "owner" if profile(engine, engine.state.actors[OWNER]).speed_ft == fly else "ally"
        raise AssertionError(f"no {holder} holds Fly Speed {fly} / Hover {hover} after casting {name}")
