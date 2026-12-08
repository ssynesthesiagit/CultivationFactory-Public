"""Body Refining CL1 choices (hunt53 findings 1 and 3; L45), through real table actions with commit, reload, verify
and replay. Fixtures are synthetic sheets installed into the test's own data root.

Stomping Step (rules_text.json, tianxia.path.body_refining.feature.stomping_step): "Bonus Action. Take either the Dash
action or Disengage action." One action asks which (combat/ext/bodya_body_refining.py dash_or_disengage); Disengage
protects the rest of the turn's movement from Opportunity Attacks and ends with the turn; Thousand-Mile Legs follows
either choice.

Iron Fist (tianxia.path.body_refining.feature.iron_fist): "Your unarmed strike may deal Bludgeoning, Piercing, or
Slashing damage. Choose the damage type when you make the attack." A player-controlled owner is asked for every strike --
each attack of the Attack action, and a reaction counter that borrows the Iron Fist on an AI creature's turn; an AI
owner chooses automatically. Iron Meridian Body keeps adding Force (combat/ext/body_iron_fist.py). The attack ability is
the owner's 2026-09-30 ruling (highest of STR/DEX/CON unless the sheet records a choice; tests/test_attack_abilities.py).
"""
import copy
import json
import zipfile

import pytest

from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
from combat.tabletop import ButtonStore
from combat.tabletop_service import TabletopService
from tests.test_zones import ROOT, SHEET

IRON_FIST = "tianxia.path.body_refining.feature.iron_fist"
EXTRA_ATTACK = "tianxia.path.body_refining.feature.extra_attack"
STOMPING_STEP = "tianxia.path.body_refining.feature.stomping_step"
LEGS = "tianxia.subpath.body.sky_treading_tendon_school.feature.thousand_mile_legs"
STOMP_CHOICE = "choice:needle.dash_or_disengage"
SPHERE = "tianxia.sphere.iron_fist"
COUNTER_PALM = "TAL_IRON_FIST_COUNTER_PALM"
MERIDIAN = "TAL_IRON_FIST_IRON_MERIDIAN_BODY"
CHOICE = "choice:needle.iron_fist_damage_type"
FIST, FOE_PROJECT = "1f157000-0001", "1f157000-0002"  # portable-character ids (hex, like the Factory's)
ME, FOE = FACTORY_ACTOR_PREFIX + FIST, FACTORY_ACTOR_PREFIX + FOE_PROJECT
COUNTER_TRIGGER = "A creature within reach misses you with a melee attack"


def sheet(*, path=(IRON_FIST,), talents=(), sphere=False, cl=5, ac=10, name="Iron Fist Tester"):
    out = copy.deepcopy(SHEET)
    out["identity"].update(display_name=name, cultivation_level=cl, proficiency_bonus=3 if cl < 9 else 4, path="Body Refining")
    stats = out["ability_scores_and_statistics"]
    stats["armor_class"]["base_value"] = ac
    stats["primary_resource"] = {"name": "Stamina", "maximum": 30}
    out["path_and_subpath"] = {"path_feature_record_ids": list(path)}
    out["spheres_and_talents"] = {"sphere_record_ids": [SPHERE] if (sphere or talents) else [],
                                 "learned_talent_record_ids": list(talents)}
    return out


def install(root, project, owner_sheet):
    folder = root / "portable_characters" / project
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "current.zip", "w") as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(owner_sheet))


def table_fight(root, me_sheet, foe_sheet, *, me_mode="MANUAL", seed="IRON-TYPE", ask_me=False):
    install(root, FIST, me_sheet)
    install(root, FOE_PROJECT, foe_sheet)
    if ask_me:  # the sheet's Reactions setting "Ask me": the player answers its reactions on other creatures' turns
        ButtonStore(root / "tabletop_buttons").save_reactions(FIST, {"mode": "ask"}, set())
    combat = CombatService(ROOT, root)
    combat.tabletop_maps.save({"display_name": "Iron court", "width_squares": 10, "height_squares": 10,
                               "starts": {"team1": [[3, 4]], "team2": [[4, 4]]}, "walls": []})
    view = combat.create_factory_match(project_ids=[FIST], opponent_actor_ids=[FOE], control_modes={ME: me_mode, FOE: "LOCAL_AUTO"},
                                       arena_id="battlefield:map.iron-court", match_seed=seed)
    return combat, TabletopService(combat, root), view["match_id"]


def until_my_turn(combat, mid):
    for _ in range(12):
        if combat._load_session(mid).engine.state.current_actor_id == ME:
            return
        combat.local_step(mid)
    raise AssertionError("the Iron Fist fighter never got a turn")


def act(table, mid, candidate_id, menu, answer):
    """Commit one table action; ``answer(prompt)`` returns the option ids for each prompt (None declines)."""
    answers, prompts = [], []
    for _ in range(12):
        result = table.act(mid, candidate_id, menu["decision_id"], menu["state_version"], 0, answers)
        if result["status"] != "REACTION_REQUIRED":
            assert result["status"] == "COMMITTED", result
            return prompts
        prompt = result["reaction"]
        prompts.append(prompt)
        picked = answer(prompt)
        answers.append({**prompt["context"], "selection": "DECLINE" if picked is None else "USE", "option_ids": list(picked or [])})
    raise AssertionError("more prompts than one action can ask")


def options(prompt):
    return [row["id"] for row in (prompt.get("choice") or {}).get("options") or []]


def committed(engine, start, actor, source=None):
    return [e for e in engine.events[start:] if e.event_type == "DAMAGE_COMMITTED" and e.actor_id == actor
            and (source is None or e.source_definition_id == source)]


def reload_and_replay(root, combat, mid):
    fresh = CombatService(ROOT, root)
    session = fresh._load_session(mid)
    assert session.engine.state.model_dump(mode="json") == combat._load_session(mid).engine.state.model_dump(mode="json")
    assert TabletopService(fresh, root).events(mid, 0) == TabletopService(combat, root).events(mid, 0)
    assert session.verify()["status"] == "PASS"
    assert session.mechanical.replay()["status"] == "PASS"
    return session.engine




def pin_counter_palm_trigger(monkeypatch):
    """Compile Counter Palm from its printed trigger even where the public export has scrambled it.

    A Reaction's kind is read from the printed trigger sentence at compile time
    (combat/factory_compiler.py; combat/reaction_triggers.py), and the public test export replaces every long
    printed sentence in the authority data with deterministic pseudo-words, so a public run would compile
    Counter Palm as an unsupported trigger and these routing tests would never reach the prompt they assert.
    Pinning the rule's own sentence restores nothing else: on a private run the file already says exactly this,
    so this is a no-op there, and every other field of the mechanic (attack, cost, on-hit) stays the shipped data.
    """
    from combat import factory_compiler

    original = factory_compiler._read_compilation_authority

    def read(path):
        authority, sha256 = original(path)
        mechanics = copy.deepcopy(authority["mechanics"])
        mechanics[COUNTER_PALM]["activation"]["trigger"] = COUNTER_TRIGGER
        return {**authority, "mechanics": mechanics}, sha256

    monkeypatch.setattr(factory_compiler, "_read_compilation_authority", read)


def test_the_pinned_counter_palm_trigger_compiles_as_a_miss_reaction(monkeypatch):
    """Regression for the export: the printed trigger must still compile Counter Palm's Reaction.

    Without the pin, a scrambled authority classifies the trigger as unsupported and the bundle carries no
    Counter Palm reaction row at all (``diagnostics["skipped"]["reaction"] == ["Counter Palm"]``).
    """
    from combat.factory_compiler import compile_character

    pin_counter_palm_trigger(monkeypatch)
    bundle = compile_character(sheet(talents=(COUNTER_PALM,)), actor_id=ME)
    rows = [row for row in bundle["typed_reactions"] if row["feature_id"] == COUNTER_PALM]
    assert rows and rows[0]["kind"] == "missed", bundle["diagnostics"]["skipped"]["reaction"]


def pin_foes_melee_attack(combat):
    """Make the sparring foe's own turn start with its melee attack.

    Counter Palm's printed trigger is "A creature within reach misses you with a melee attack", so these
    tests need the foe to actually attack this fixture's Armor Class 40 target. The shipped AI now scores
    Grapple's control above an attack that almost never lands (the 2026-10-19 tactical-scoring batch,
    e5f78efb and later), so a fight left entirely to the controller grapples instead. The reaction routing
    is what these tests are about, so the foe's primary action is pinned; its rolls, the prompts and the
    commit/reload stay the shipped paths. Every other actor keeps the real controller.
    """
    from combat.gate4_adapters import ManualControllerAdapter

    real = combat.controller

    class PinnedFoe:
        def choose_primary_action(self, context):
            # Match the compiled unarmed attack by its source id, not its display name: printed text is
            # presentation and the published test corpus rewrites it.
            candidate = next((row for row in context.legal_candidates
                              if row.actor_id == FOE and row.source_definition_id.endswith(".natural.iron_fist")
                              and ME in row.target_ids), None)
            if candidate is None:
                return real.choose_primary_action(context)
            return ManualControllerAdapter(lambda _context: (candidate.candidate_id, ())).choose_primary_action(context)

        def __getattr__(self, name):
            return getattr(real, name)

    combat.controller = PinnedFoe()
    return real




def test_ai_owner_chooses_the_counter_damage_type_without_asking(tmp_path, monkeypatch):
    pin_counter_palm_trigger(monkeypatch)
    combat, table, mid = table_fight(tmp_path, sheet(talents=(COUNTER_PALM,), ac=40),
                                     sheet(ac=1, name="Raging Brawler"), me_mode="LOCAL_AUTO", seed="IRON-COUNTER", ask_me=True)
    real = pin_foes_melee_attack(combat)
    start = len(combat._load_session(mid).engine.events)
    for _ in range(30):
        engine = combat._load_session(mid).engine
        if committed(engine, start, ME, COUNTER_PALM) or engine.state.terminal_result is not None:
            break
        assert table.auto_step(mid, 0, [])["status"] != "REACTION_REQUIRED"
    combat.controller = real
    engine = reload_and_replay(tmp_path, combat, mid)
    counters = committed(engine, start, ME, COUNTER_PALM)
    assert counters and {e.payload["damage_type"] for e in counters} == {"BLUDGEONING"}  # nothing resists: the first listed


def test_an_unarmed_strike_without_the_iron_fist_feature_asks_nothing(tmp_path):
    combat, table, mid = table_fight(tmp_path, sheet(path=(), talents=("TAL_IRON_FIST_IRON_FIST_TRAINING",)),
                                     sheet(path=(), ac=1, name="Target Dummy"))
    until_my_turn(combat, mid)
    engine = combat._load_session(mid).engine
    strike = next(c for c in engine.legal_candidates() if ".natural." in c.source_definition_id and FOE in c.target_ids)
    prompts = act(table, mid, strike.candidate_id, table.state(mid)["menu"], lambda prompt: options(prompt)[:1])
    assert not [p for p in prompts if p["context"]["reaction_source_id"] == CHOICE]
    reload_and_replay(tmp_path, combat, mid)


# ------------------------------------------------------------------------------------------------ Stomping Step
def stomp(table, combat, mid, choice):
    engine = combat._load_session(mid).engine
    [candidate] = [c for c in engine.legal_candidates() if c.display_name == "Stomping Step" and c.actor_id == ME]
    prompts = act(table, mid, candidate.candidate_id, table.state(mid)["menu"], lambda prompt: [choice])
    assert [p["context"]["reaction_source_id"] for p in prompts] == [STOMP_CHOICE]
    assert options(prompts[0]) == ["dash", "disengage"]
    labels = [row["label"] for row in prompts[0]["choice"]["options"]]
    assert labels[0].startswith("Dash: ") and labels[1].startswith("Disengage: ") and "Opportunity Attacks" in labels[1]
    return combat._load_session(mid).engine


def move_away(table, combat, mid):
    """Commit a real table move to a reachable cell more than 5 feet from the foe; the events it added."""
    engine = combat._load_session(mid).engine
    foe = engine.state.actors[FOE]
    away = [c for c in engine.legal_candidates() if c.actor_id == ME and c.destination is not None and c.display_name.startswith("Move")
            and max(abs(c.destination.x - foe.position.x), abs(c.destination.y - foe.position.y)) >= 3]
    assert away, "no cell away from the foe is reachable"
    candidate = max(away, key=lambda c: (abs(c.destination.x - foe.position.x) + abs(c.destination.y - foe.position.y), c.candidate_id))
    start = len(engine.events)
    act(table, mid, candidate.candidate_id, table.state(mid)["menu"], lambda prompt: options(prompt)[:1])
    return combat._load_session(mid).engine.events[start:]


def opportunity_attacks(events):
    return [e for e in events if e.event_type == "ATTACK_ROLLED" and e.actor_id == FOE and "opportunity" in e.source_definition_id]








