"""Per-fight ownership must not answer for another fight in the same process (combat/ext/fight_ownership.py).

The Sand, Brute, Destruction and Follow-Through plug-ins used to answer "does this creature own this talent?"
from a dict at module level, keyed by the character's actor id. A Factory actor id is a stable
``"actor:factory." + project id``. Sand and Destruction skipped a sphere-absent compile without clearing the
old entry; Brute also skipped sphere-absent compiles but overwrote the entry when Brute was present.
Follow-Through overwrote its entry on each compile. Thus compiling a same-id non-owner could also remove
ownership from a still-live earlier Brute fight.
Sand Step's rider is the sharp case: it reads the flag for the creature being *attacked*, so a stale True from
an unrelated fight handed an unrelated creature the Opportunity Attack Disadvantage.

The interleaving tests build fight A and then fight B with the same actor id in one process, checking that each
is judged only by what it compiled itself. The first assertion in each pair is the same fight-A behaviour as
before, so a pass means the fix did not change the working case. Some assertions are behaviour pins rather
than failures on base; the report records which regression demonstrates each leak.

Brute and Follow-Through tests drive real table actions. Service tests commit/reload ownership rows and
continue a pre-change Factory fixture (tests/fixtures/mmx32_legacy_ownership_bundle.json, compiled at 65cf60c9).
Names-only legacy evidence is tested separately from explicitly synthetic exact-ID ownership evidence:
saved fights load their frozen bundles instead of recompiling their characters.
"""
import pytest

from combat.ext import destruction_blast, gu_sand, lane4_brute
from tests.test_auto_gu import ME, _bundle, _engine, _lay_sand_at
from tests.h1_support import FOE as H1_FOE

# Imported inside the tests that read it, so this file still collects on the base commit (65cf60c9), where
# combat/ext/fight_ownership.py does not exist -- that is how the four Sand/Brute/Destruction/Follow-Through
# tests below are shown failing there.

BRUTE_SPHERE = "tianxia.sphere.brute"
SAND_SPHERE = "tianxia.sphere.sand"
DESTRUCTION_SPHERE = "tianxia.sphere.destruction"
BRUTAL_SHOVE = "BRUTE_BASE_BRUTAL_SHOVE"


class _OpportunityCtx:
    """The slice of the attack Context the attack_mode hook reads: an opportunity attack, and its engine."""

    typed = {"opportunity_of": "action:some.weapon"}

    def __init__(self, engine):
        self.engine = engine


def test_sand_step_rides_the_current_fight_s_own_row_and_not_an_earlier_fight_s():
    """Fight A owns Sand Step and stands in its own Sand Terrain; fight B is the same actor id without the
    talent, and its opportunity attacks are untouched even though its own Sand Terrain is there."""
    owner = _bundle(["TAL_SAND_SAND_STEP"], [SAND_SPHERE])
    fight_a = _engine(owner)
    me_a = fight_a.state.actors[ME]
    _lay_sand_at(fight_a, ME, (me_a.position.x, me_a.position.y))
    assert gu_sand.sand_step(_OpportunityCtx(fight_a), me_a) == "DISADVANTAGE"  # unchanged behaviour

    # The same character id, rebuilt for a fight that never learned Sand Step: a Brute instead.
    later = _bundle(["TAL_BRUTE_HAMMER"], [BRUTE_SPHERE], granted=[BRUTAL_SHOVE])
    fight_b = _engine(later, foe_at=(9, 9))
    me_b = fight_b.state.actors[ME]
    _lay_sand_at(fight_b, ME, (me_b.position.x, me_b.position.y))  # the terrain is present; the talent is not
    assert gu_sand.sand_step(_OpportunityCtx(fight_b), me_b) is None


def test_abrading_ward_scours_only_for_a_fight_whose_owner_owns_it():
    """Fight A's owner has Abrading Ward and wounds a hostile creature starting its turn in its sand; in the
    next fight the same actor id owns no ward, so nothing is scoured."""
    owner = _bundle(["TAL_SAND_ABRADING_WARD"], [SAND_SPHERE])
    fight_a = _engine(owner)
    me_a, foe_a = fight_a.state.actors[ME], fight_a.state.actors[H1_FOE]
    _lay_sand_at(fight_a, ME, (foe_a.position.x, foe_a.position.y))
    before = foe_a.current_hp
    gu_sand.abrading_ward(fight_a, foe_a)
    assert foe_a.current_hp == before - me_a.proficiency_bonus  # unchanged behaviour

    later = _bundle(["TAL_BRUTE_HAMMER"], [BRUTE_SPHERE], granted=[BRUTAL_SHOVE])
    fight_b = _engine(later, foe_at=(4, 6))
    me_b, foe_b = fight_b.state.actors[ME], fight_b.state.actors[H1_FOE]
    _lay_sand_at(fight_b, ME, (foe_b.position.x, foe_b.position.y))
    before = foe_b.current_hp
    gu_sand.abrading_ward(fight_b, foe_b)
    assert foe_b.current_hp == before


def test_brute_hammer_ownership_is_its_own_fight_s_row():
    from combat.ext import fight_ownership, gu_brute

    fight_a = _engine(_bundle(["TAL_BRUTE_HAMMER", "TAL_BRUTE_BREAK_DEFENSES"], [BRUTE_SPHERE], granted=[BRUTAL_SHOVE]))
    assert fight_ownership.owns_block(fight_a, fight_a.state.actors[ME], gu_brute.HAMMER_BLOCK)
    assert fight_ownership.owns_block(fight_a, fight_a.state.actors[ME], gu_brute.BREAK_DEFENSES_BLOCK)

    fight_b = _engine(_bundle(["TAL_BRUTE_FOCUSED_MIGHT"], [BRUTE_SPHERE], granted=[BRUTAL_SHOVE]))
    me_b = fight_b.state.actors[ME]
    assert not fight_ownership.owns_block(fight_b, me_b, gu_brute.HAMMER_BLOCK)
    assert not fight_ownership.owns_block(fight_b, me_b, gu_brute.BREAK_DEFENSES_BLOCK)


def test_destruction_refinement_ownership_is_its_own_fight_s_row():
    """The three refinements that compiled no action of their own -- Hammer Through the Line, Ruinous
    Interruption and Break the Guard -- are read off the fight's own "destruction" rows like the other five.

    Fight B is the same actor id built without the Destruction sphere at all, which is the shape that leaked: the
    old compile hook returned early for a character whose sphere was absent and left the previous fight's entry
    standing, so the refinements below read as owned in a fight that never compiled them."""
    owned = ["tianxia.talent.destruction.ruinous_interruption", "tianxia.talent.destruction.break_the_guard",
             "tianxia.talent.destruction.hammer_through_the_line"]
    fight_a = _engine(_bundle(owned, [DESTRUCTION_SPHERE]))
    me_a = fight_a.state.actors[ME]
    for kind in ("ruinous", "break_guard", "hammer"):
        assert destruction_blast._has(fight_a, me_a, kind), kind

    fight_b = _engine(_bundle(["TAL_BRUTE_HAMMER"], [BRUTE_SPHERE], granted=[BRUTAL_SHOVE]))
    me_b = fight_b.state.actors[ME]
    for kind in ("ruinous", "break_guard", "hammer"):
        assert not destruction_blast._has(fight_b, me_b, kind), kind
    # The one Destruction talent fight A owned is still decided by fight A's own rows, not by a shared cache.
    assert destruction_blast._has(fight_a, me_a, "ruinous")


def test_follow_through_mark_needs_the_shove_this_fight_compiled():
    """Follow-Through's own shove action is its per-fight record of the talent; a fight that compiled no such
    action cannot put the mark on a creature."""
    from combat.ext import fight_ownership

    fight_a = _engine(_bundle(["TAL_BRUTE_FOLLOW_THROUGH"], [BRUTE_SPHERE], granted=[BRUTAL_SHOVE]))
    assert fight_ownership.owns_granted_action(fight_a, fight_a.state.actors[ME], lane4_brute.FOLLOW_THROUGH_ACTION)

    fight_b = _engine(_bundle(["TAL_BRUTE_HAMMER"], [BRUTE_SPHERE], granted=[BRUTAL_SHOVE]))
    assert not fight_ownership.owns_granted_action(fight_b, fight_b.state.actors[ME], lane4_brute.FOLLOW_THROUGH_ACTION)


# ------------------------------------------------------------------ combat level, not row lookups
# The queries above prove the *records*; these two prove the *effects*, by driving the hooks through a real
# table action in two same-id fights in one process. A hook that kept reading a shared cache -- or a marker
# and its call site that drifted apart -- fails here even when every ownership query still answers correctly.
# Both drive the hooks the way the lanes' own combat tests do, through test_auto_lane4's Brute harness.

FOLLOW_THROUGH_SHOVE = "Follow-Through: Brutal Shove"


def _brute_duel(talents):
    """A Brute duel from the lane-4 harness: ME beside the foe with a short axe, the foe failing every save."""
    import test_auto_lane4 as lane4

    return lane4._brute_engine(talents, kit=lane4.t.AXE_KIT)


def _names(lane4, engine):
    return lane4.t._legal(engine)


def test_break_defenses_hands_advantage_only_in_the_fight_that_owns_it():
    """Break Defenses after a successful shove, at table level, in two same-id fights in one process.

    Fight A owns the talent and its shove leaves the "the next attack made against it has Advantage" modifier on
    the foe. Fight B is the same sphere rebuilt without the talent. The old Brute compile hook overwrote the
    same-id cache entry, so resuming A after compiling B could lose A's advantage. Fight B still owns
    Brutal Shove, so the shove really resolves there and the hook under test is really reached; a Brute-free
    fight B would grant nothing simply because nothing could shove, which proves nothing about ownership.
    """
    import test_auto_lane4 as lane4
    from tests.h1_support import FOE as H1_FOE

    def shove_and_advantage(talents=(), engine=None):
        """A Brute duel, one shove, and what the shoved creature was left with."""
        if engine is None:
            bundle = lane4.t._bundle(BRUTE_SPHERE, talents, lane4.t.AXE_KIT)
            engine = lane4.t._engine(bundle, foe_at=(4, 6))
        foe = engine.state.actors[H1_FOE]
        for key in list(foe.saving_throws):
            foe.saving_throws[key] = -100  # the foe fails every save, so the shove resolves the same way
        shoved = False
        for _attempt in range(20):
            me = engine.state.actors[lane4.ME]
            me.action_available = True
            engine.state.current_actor_id = lane4.ME
            if "Brutal Shove" not in _names(lane4, engine):
                break
            lane4.t._use(engine, "Brutal Shove")
            shoved = True
            if any(m.target_field == "incoming_attack_mode" for m in foe.modifiers.values()):
                break
        return engine, shoved, any(m.target_field == "incoming_attack_mode" for m in foe.modifiers.values())

    engine_a, shoved_a, advantage_a = shove_and_advantage(["TAL_BRUTE_BREAK_DEFENSES"])
    assert shoved_a, "fight A never got to shove, so this test would prove nothing"
    assert advantage_a, "fight A owns Break Defenses but the shove granted no next-attack advantage"

    # Same sphere, same Brutal Shove, no Break Defenses: the talent is the only difference between the fights.
    _engine_b, shoved_b, advantage_b = shove_and_advantage(["TAL_BRUTE_HAMMER"])
    assert shoved_b, (
        "fight B owns no Break Defenses but could not shove at all, so the assertion below would pass without "
        "ever reaching the hook it is meant to test")
    assert not advantage_b, (
        "fight B owns no Break Defenses but still granted the shoved creature the next-attack advantage")

    # Both fights are still live at once, and the one compiled first is still judged by its own rows.
    from combat.ext import fight_ownership, gu_brute

    me_a = engine_a.state.actors[lane4.ME]
    foe_a = engine_a.state.actors[H1_FOE]
    foe_a.modifiers.clear()
    foe_a.conditions.clear()
    foe_a.position = Position(x=4, y=6)
    me_a.position = Position(x=3, y=6)
    assert not any(m.target_field == "incoming_attack_mode" for m in foe_a.modifiers.values())
    _, resumed_shove, resumed_advantage = shove_and_advantage(engine=engine_a)
    assert resumed_shove, "fight A never executed its resumed shove after B compiled"
    assert resumed_advantage, "fight A's resumed shove lost Break Defenses after B compiled"
    assert fight_ownership.owns_block(engine_a, me_a, gu_brute.BREAK_DEFENSES_BLOCK)


def test_follow_through_offers_its_bonus_action_shove_only_in_the_fight_that_owns_it():
    """Follow-Through after a damaging melee weapon hit, at table level, in the same two-fights shape.

    The talent's visible effect is the bonus-action shove it offers, so that is what is asserted: fight A's axe
    hit deals damage and the button appears; fight B's equally damaging hit offers nothing."""
    import test_auto_lane4 as lane4

    def shove_offered_after_a_hit(talents):
        engine, foe = _brute_duel(talents)
        me = engine.state.actors[lane4.ME]
        me.action_available = True
        engine.state.current_actor_id = lane4.ME
        assert FOLLOW_THROUGH_SHOVE not in _names(lane4, engine), "nothing has been damaged yet"
        for _attempt in range(25):
            me.action_available = True
            engine.state.current_actor_id = lane4.ME
            if "Fu (Short Axe) attack" not in _names(lane4, engine):
                break
            before = foe.current_hp
            lane4.t._use(engine, "Fu (Short Axe) attack")
            if foe.current_hp < before:
                break
        else:
            raise AssertionError("the axe never dealt damage, so the test would prove nothing")
        return FOLLOW_THROUGH_SHOVE in _names(lane4, engine)

    assert shove_offered_after_a_hit(["TAL_BRUTE_FOLLOW_THROUGH"]), (
        "fight A owns Follow-Through but no bonus-action shove was offered after a damaging melee hit")
    assert not shove_offered_after_a_hit(["TAL_BRUTE_HAMMER"]), (
        "fight B never owned Follow-Through but still offered the bonus-action shove after a damaging hit")


@pytest.mark.parametrize("module", ["gu_sand", "gu_brute", "destruction_blast", "lane4_brute"])
def test_no_plugin_keeps_per_fight_ownership_outside_the_fight(module):
    """The four plug-ins that used to hold a module-level cache hold none: every global in them is a constant
    (an id, a label, a table) or a registration, never a per-fight record."""
    from combat.ext import destruction_blast, gu_brute, gu_sand, lane4_brute

    loaded = {"gu_sand": gu_sand, "gu_brute": gu_brute, "destruction_blast": destruction_blast,
              "lane4_brute": lane4_brute}[module]
    # An all-caps public name is a table of ids, labels or choices (destruction_blast's TYPES and its like): a
    # constant, written once at import. A private mutable one is the shape the per-fight cache took, so it is
    # what this refuses -- including "_OWNED", whose name reads as upper case to str.isupper().
    mutable = {name for name, value in vars(loaded).items()
               if not name.startswith("__") and isinstance(value, (dict, list, set))
               and not (name.isupper() and not name.startswith("_"))}
    assert not mutable, f"{module} holds mutable module state: {sorted(mutable)}"


# ------------------------------------------- table level: commit, reload, and a fight saved before the rows
# The rows above are built in memory; these two go through the combat service, so the ownership records are
# written with the match, committed, and read back by a *fresh* service -- the boundary where a value stored in
# fight state has to survive, and where a fight saved before the rows existed is continued.

import json  # noqa: E402
import zipfile  # noqa: E402
from pathlib import Path  # noqa: E402

from combat.gate2_runtime_models import Position  # noqa: E402
from combat.gate3_storage import TYPED_BUNDLES_FILE  # noqa: E402
from combat.gate5_service import FACTORY_ACTOR_PREFIX as PREFIX, CombatService  # noqa: E402
from tests.rider_sheet_support import sheet as c10_sheet  # noqa: E402

LEGACY_FIXTURE = Path(__file__).parent / "fixtures/mmx32_legacy_ownership_bundle.json"
APP_ROOT = Path(__file__).resolve().parents[1]
WATCHED = ["TAL_SAND_ABRADING_WARD", "TAL_SAND_SAND_STEP", "TAL_BRUTE_BREAK_DEFENSES",
           "tianxia.talent.destruction.hammer_through_the_line",
           "tianxia.talent.destruction.ruinous_interruption", "tianxia.talent.destruction.break_the_guard"]


def _install(userdata, project_id, doc):
    folder = userdata / "portable_characters" / project_id
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "current.zip", "w") as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(doc))


def _owner_sheet(project_id):
    """A character owning every talent whose ownership is recorded by a row."""
    return c10_sheet(WATCHED, sphere="tianxia.sphere.sand", items=("tianxia.mortal.weapon.jian",))


def _table(userdata, project_id="gu", monkeypatch=None, legacy=False, legacy_drop=(), foe_sheet=None,
           legacy_exact=False):
    _install(userdata, project_id, _owner_sheet(project_id))
    _install(userdata, "foe", foe_sheet if foe_sheet is not None
             else c10_sheet([], items=("tianxia.mortal.weapon.jian",)))
    if legacy:
        from combat import factory_compiler

        saved = json.loads(LEGACY_FIXTURE.read_text())["bundles"][0]
        if legacy_exact:
            # A supported identity-bearing saved bundle, distinct from the historical names-only fixture.
            saved["typed_passives"].extend({"feature_id": fid} for fid in WATCHED if ".destruction." in fid
                                           and not (legacy_drop and fid.endswith("hammer_through_the_line")))
        for name in legacy_drop:
            skipped = saved["diagnostics"]["skipped"]
            skipped["passive"] = [entry for entry in skipped["passive"] if entry != name]
        original = factory_compiler.compile_character

        def compile_legacy(sheet, **kwargs):
            if kwargs.get("actor_id") == PREFIX + project_id:
                return json.loads(json.dumps(saved))
            return original(sheet, **kwargs)

        monkeypatch.setattr(factory_compiler, "compile_character", compile_legacy)
    service = CombatService(APP_ROOT, userdata)
    match_id = service.create_factory_match(project_ids=[project_id],
                                            opponent_actor_ids=[PREFIX + "foe"], match_seed="MMX32-OWNERSHIP")["match_id"]
    return service, match_id


def _commit_and_reload(userdata, service, match_id, steps=2):
    """Take a few real table steps (each one commits the fight), then read it back with a brand new service."""
    for _ in range(steps):
        result = service.local_step(match_id)
        assert (result.get("match") or result).get("state") is not None
    session = CombatService(APP_ROOT, userdata)._load_session(match_id)
    assert session.mechanical.replay()["status"] == "PASS", "the committed fight must still replay"
    return session.engine


def test_the_ownership_rows_survive_a_table_commit_and_reload(tmp_path):
    """A committed fight keeps every ownership record, Abrading Ward's integer Proficiency Bonus included.

    The Proficiency Bonus is the one number these rows carry, and it is what the Ward's damage is computed from,
    so it is asserted as an ``int`` after the reload rather than merely being present."""
    service, match_id = _table(tmp_path)
    engine = _commit_and_reload(tmp_path, service, match_id)
    me = engine.state.actors[PREFIX + "gu"]
    rows = {row.get("block"): row for row in engine.typed_passive_rows.get(me.entity_id, [])}
    assert {"sand_ward", "brute_break_defenses", "destruction", "sand_step"} <= set(rows)
    ward = rows["sand_ward"]
    assert ward["feature_id"] == "TAL_SAND_ABRADING_WARD"
    assert isinstance(ward["pb"], int) and ward["pb"] == me.proficiency_bonus, (
        f"the Ward's saved Proficiency Bonus must be the character's own integer, got {ward['pb']!r}")
    # And the reloaded fight can still run the effect that number feeds.
    foe = next(a for a in engine.state.actors.values() if a.team_id != me.team_id)
    _lay_sand_at(engine, me.entity_id, (foe.position.x, foe.position.y))
    before = foe.current_hp
    gu_sand.abrading_ward(engine, foe)
    assert foe.current_hp == before - me.proficiency_bonus


@pytest.mark.parametrize("hammer_owned,legacy_exact", [(True, True), (False, True), (False, False)],
                         ids=["exact_owner", "exact_non_owner", "ambiguous_names"])
def test_a_fight_saved_before_the_rows_keeps_its_destruction_refinements_after_reload(
        tmp_path, monkeypatch, hammer_owned, legacy_exact):
    """A fight whose bundle was compiled before these rows existed is continued from its own saved file.

    Exact feature ids preserve ownership without a block row; Break the Guard also has its own buttons.
    Historical Hammer/Ruinous names alone are ambiguous and must not grant those refinements. All cases
    run the same collision, separating Hammer's own damage from the blast's hit.
    """
    service, match_id = _table(tmp_path, monkeypatch=monkeypatch, legacy=True,
                               legacy_drop=() if hammer_owned or not legacy_exact else ("Hammer Through the Line",),
                               legacy_exact=legacy_exact)
    bundle_path = service._match_dir(match_id) / TYPED_BUNDLES_FILE
    engine = _commit_and_reload(tmp_path, service, match_id)
    saved_bytes = bundle_path.read_bytes()

    me = engine.state.actors[PREFIX + "gu"]
    assert not [row for row in engine.typed_passive_rows.get(me.entity_id, []) if row.get("block") == "destruction"], (
        "this fixture is meant to be a pre-row save, so it must carry no destruction row")
    assert destruction_blast._has(engine, me, "break_guard")
    assert destruction_blast._has(engine, me, "ruinous") is legacy_exact
    assert destruction_blast._has(engine, me, "hammer") is hammer_owned, (
        "Hammer Through the Line needs exact ownership evidence, never a display name")

    # The effect itself, not just the lookup: Crushing Break shoves the foe into the map edge, and Hammer
    # Through the Line adds its own Destruction Die on that collision.
    from tests.test_auto_destruction import CRUSHING  # noqa: F401  (the blast type's printed name is read from the engine)
    engine.state.actors[me.entity_id].position = Position(x=2, y=6)
    foe = next(a for a in engine.state.actors.values() if a.team_id != me.team_id)
    foe.position = Position(x=1, y=6)
    engine.state.current_actor_id = me.entity_id
    me.action_available = True
    choose = next((c for c in engine.legal_candidates() if c.display_name == "Blast Type: Crushing Break"), None)
    assert choose is not None, "the legacy save kept its own Blast Type choices"
    engine.execute_intent(_intent(engine, "Blast Type: Crushing Break", me.entity_id))
    # The boundary: the blast type choice above is a setting step, and everything it committed would otherwise be
    # counted as part of the collision below. Hammer's own die is recognised by the reason it was rolled with
    # ("...:hammer"), not by counting damage packets, which the blast's own hit already provides.
    rolls_before, events_before = len(engine.rolls), len(engine.events)
    me.action_available = True
    engine.execute_intent(_intent(engine, "Destructive Blast", me.entity_id, target_id=foe.entity_id))

    hammer_rolls = [roll for roll in engine.rolls[rolls_before:] if str(roll.reason or "").endswith(":hammer")]
    damages = [e for e in engine.events[events_before:]
               if e.event_type == "DAMAGE_COMMITTED" and foe.entity_id in (e.target_ids or ())]
    assert damages, "the blast itself must have dealt its own damage, or this case proves nothing"
    if hammer_owned:
        assert len(hammer_rolls) == 1, (
            "Hammer Through the Line did not roll its own Destruction Die on the collision: "
            f"{[roll.reason for roll in engine.rolls[rolls_before:]]}")
        assert len(damages) >= 2, "Hammer Through the Line rolled but did not add its own damage on the collision"
    else:
        assert not hammer_rolls, (
            "a save that never claimed Hammer Through the Line still rolled its collision die: "
            f"{[roll.reason for roll in hammer_rolls]}")
        assert len(damages) == 1, "the control rolled more damage than the blast's own hit"

    # Continued, not migrated: reloading again must not rewrite the saved bundle.
    reloaded = CombatService(APP_ROOT, tmp_path)._load_session(match_id)
    assert reloaded.engine.state.actors[PREFIX + "gu"].entity_id == me.entity_id
    assert bundle_path.read_bytes() == saved_bytes, "the saved fight was rewritten instead of continued"


def test_a_name_alone_does_not_grant_a_refinement_to_another_creature(tmp_path, monkeypatch):
    """Two creatures in one fight, and only the one with exact ownership evidence keeps the ability.

    A pre-row save records a talent it never automated by *display name* only. That name is not an identity:
    the compiler writes a forged Technique's user-supplied name into the very same list whenever the technique's
    economy is neither an action nor a bonus action, so any creature can put "Break the Guard" or "Hammer Through
    the Line" in its own bundle. This foe's bundle is built to hold exactly those two names, and it must still be
    refused all three refinements while the identity-bearing saved owner beside it keeps them."""
    forged = c10_sheet([], items=("tianxia.mortal.weapon.jian",))
    forged["forged_techniques"] = [{"name": name, "action_type": "free"} for name in
                                   ("Break the Guard", "Hammer Through the Line", "Ruinous Interruption")]
    service, match_id = _table(tmp_path, monkeypatch=monkeypatch, legacy=True, legacy_exact=True, foe_sheet=forged)
    engine = _commit_and_reload(tmp_path, service, match_id)

    me = engine.state.actors[PREFIX + "gu"]
    foe = next(a for a in engine.state.actors.values() if a.team_id != me.team_id)
    # The premise: the collision really is in this creature's own saved bundle, under the same names.
    foe_bundle = next(b for b in engine.typed_bundle_documents if b.get("actor_id") == foe.entity_id)
    skipped = set(((foe_bundle.get("diagnostics") or {}).get("skipped") or {}).get("passive") or ())
    assert {"Break the Guard", "Hammer Through the Line", "Ruinous Interruption"} <= skipped, (
        f"this fixture is meant to be a name collision, but the foe's own save lists {sorted(skipped)}")
    assert not [row for row in engine.typed_passive_rows.get(foe.entity_id, [])
                if row.get("block") == "destruction"], "the foe compiles no destruction row of its own"

    for kind in ("hammer", "ruinous", "break_guard"):
        assert destruction_blast._has(engine, me, kind), f"the saved owner lost the {kind} refinement"
        assert not destruction_blast._has(engine, foe, kind), (
            f"a different creature owning a talent of the same name was granted the {kind} refinement")


@pytest.mark.parametrize("saved", [False, True], ids=["current", "saved_pre_row"])
@pytest.mark.parametrize("blast_type", ["Crushing Break", "Staggering Break"])
def test_same_family_names_do_not_grant_destruction_refinements(tmp_path, monkeypatch, saved, blast_type):
    """A real Destruction user with forged refinement names stays a non-owner beside an actual owner."""
    from combat import factory_compiler

    talent = "tianxia.talent.destruction." + blast_type.lower().replace(" ", "_")
    forged = c10_sheet([talent], sphere=DESTRUCTION_SPHERE, dc=100)
    forged["forged_techniques"] = [{"name": name, "action_type": "free"} for name in
                                   ("Hammer Through the Line", "Ruinous Interruption")]
    if saved:
        original = factory_compiler.compile_character

        def compile_pre_row(sheet, **kwargs):
            bundle = original(sheet, **kwargs)
            if kwargs.get("actor_id") == PREFIX + "foe":
                # Model the pre-marker save format, retaining the actual Blast Type's stable id and names.
                bundle["typed_passives"] = [row for row in bundle.get("typed_passives", [])
                                            if row.get("block") != "destruction"]
            return bundle

        monkeypatch.setattr(factory_compiler, "compile_character", compile_pre_row)
    service, match_id = _table(tmp_path, foe_sheet=forged)
    engine = (_commit_and_reload(tmp_path, service, match_id) if saved
              else service._load_session(match_id).engine)
    owner = engine.state.actors[PREFIX + "gu"]
    actor = engine.state.actors[PREFIX + "foe"]
    bundle = next(b for b in engine.typed_bundle_documents if b["actor_id"] == actor.entity_id)
    assert {"Hammer Through the Line", "Ruinous Interruption"} <= set(bundle["diagnostics"]["skipped"]["passive"])
    assert any(talent in a["source_definition_id"] for a in bundle["action_catalog"])
    for kind in (("hammer", "ruinous") if blast_type == "Crushing Break" else ("ruinous", "hammer")):
        assert destruction_blast._has(engine, owner, kind), "the other creature really owns the refinement"
        assert not destruction_blast._has(engine, actor, kind), "same sphere and name are not ownership"

    actor.position, owner.position = Position(x=2, y=6), Position(x=1, y=6)
    owner.maximum_hp = owner.current_hp = 2000
    owner.conditions.clear()
    for key in owner.saving_throws:
        owner.saving_throws[key] = -100
    engine.state.current_actor_id = actor.entity_id
    actor.action_available = True
    engine.execute_intent(_intent(engine, "Blast Type: " + blast_type, actor.entity_id))
    rolls_before, events_before = len(engine.rolls), len(engine.events)
    from combat import ext
    collisions = []
    def observe_collision(ctx, target, blocked_at, remaining_ft):
        collisions.append((target.entity_id, blocked_at.x, blocked_at.y, remaining_ft))
    monkeypatch.setitem(ext._HOOKS, "collision", [*ext._HOOKS.get("collision", []), observe_collision])
    # The staged blast is a real ranged attack made at Disadvantage (a hostile is adjacent), and its draw is taken
    # from the match's deterministic d20 sequence. That sequence moved when the default arena was replaced
    # (fix/retire-original-maps, ac675719): the AI's own opening turn inside _commit_and_reload now spends an attack
    # and a damage roll first, so the saved variants drew natural 2 (total 10) and missed AC 14 -- the premise "the
    # real blast hit" no longer held even though the ownership rule was untouched. Pin this strike's draw to a
    # plain hit (11 + the action's +8 = 19, no critical) so the fixture tests ownership, not the seed.
    from combat.gate2_rolls import DeterministicRollAuthority
    real_d20 = DeterministicRollAuthority.d20
    def staged_hit(roller, **kwargs):
        roll = real_d20(roller, **kwargs)
        if str(kwargs.get("reason", "")).startswith("ATTACK:"):
            return roll.model_copy(update={"natural_result": 11, "total": roll.modifier + 11})
        return roll
    monkeypatch.setattr(DeterministicRollAuthority, "d20", staged_hit)
    actor.action_available = True
    engine.execute_intent(_intent(engine, "Destructive Blast", actor.entity_id, owner.entity_id))
    damages = [e for e in engine.events[events_before:] if e.event_type == "DAMAGE_COMMITTED"
               and owner.entity_id in (e.target_ids or ())]
    assert len(damages) == 1, "the real blast hit must resolve without Hammer's additional damage"
    assert not any(str(r.reason).endswith(":hammer") for r in engine.rolls[rolls_before:])
    assert not any(c.condition_id.endswith(("prone", "reaction_denied")) for c in owner.conditions.values())
    if blast_type == "Crushing Break":
        assert (0, 6) in engine.grid.blocked, "the arena edge is an actual blocked wall square"
        assert owner.position.x == 1, "the push stops before entering the wall"
        assert collisions == [(owner.entity_id, 0, 6, 10)], "the real collision hook was exercised"
    else:
        assert any(c.condition_id.endswith("concentration_mode") for c in owner.conditions.values()), (
            "Staggering Break's own failed-save rider must resolve")


def _intent(engine, name, actor_id, target_id=None):
    from combat.gate2_runtime_models import ActionIntent

    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    return ActionIntent(intent_id=f"mmx32:{name}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                        state_version=candidate.state_version, actor_id=actor_id,
                        target_ids=candidate.target_ids or ((target_id,) if target_id else ()))
