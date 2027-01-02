"""Flowers aspect (AUTO86, review fixes AUTO86f1): the printed words of the Flowers talents are the table's own, not the
GM's.

Every test here is at the table or service level (a real TabletopService commit, then a reload from disk), because that is
where the Flowers rules used to stop: a Drowsy condition that was never applied, a damage type the owner was never asked
for, a first Petal Dart that rolled straight, and three GM lines about Concentration that the table had already settled.
The printed text is authority/typed_mechanics/rules_text.json (TAL_FLOWERS_*, FLOWERS_BASE_FRAGRANCE); the answers live in
APP/combat/ext/flowers_aspect.py, the shared Drowsy condition (combat/ext/dreams_core.py), the shared "keep it without
Concentration" augment (combat/effect_kinds.py) and the reviewed rows of
typed_mechanics/abilities

AUTO86f1 (the pre-merge review) added the regressions AUTO86's own tests could not see:
  * the Drowsy a Soporific Pollen leaves is Flowers' own list -- Speed -10, no Reactions, Disadvantage on Wisdom (Perception)
    checks, and no Concentration penalty -- and it ends at the start of the *creature's* next turn;
  * Fragrant Mirage is read from the caster's own rows and only while its own Mirage is up;
  * the 2 CP Lingering Fragrance augment paid after the Fragrance exists is a real button that outlives Concentration;
  * the printed damage-type prompt names the creature the strike is made against.
"""
import json
from types import SimpleNamespace


from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from tests.h1_support import ROOT, script, sheet
from tests.hunt12_support import ME, FOE, candidate, fight, reload, send

FRAGRANCE = "FLOWERS_BASE_FRAGRANCE"
POLLEN = "tianxia.talent.flowers.soporific_pollen_2_cp"
DART = "TAL_FLOWERS_PETAL_DART"
MIRAGE = "tianxia.talent.flowers.fragrant_mirage_layered_bouquet_traveling_garden"
STORM = "TAL_FLOWERS_THOUSAND_PETAL_STORM"
STAMINA = "resource:core.stamina"


def flowers_fight(tmp_path, mids, *, cl=18, dc=18, foe_mids=(), ask_reactions=True, foe_at=(4, 6), **overrides):
    """The same table a hunt-12 fight builds (a real TabletopService over a compiled pair), with the attack bonus the
    tests need so a printed attack actually lands. ``foe_mids`` gives the other fighter talents of its own (the
    mixed-fighters case Fragrant Mirage's ownership reading needs); ``ask_reactions=False`` lets this fighter's own
    Reactions resolve by themselves, so the other fighter's walk past it does not stop for a question."""
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from tests.h1_support import ROOT
    from tests.lock2_support import act

    doc = sheet(list(mids), cl=cl, dc=dc, primary="Stamina", score=18)
    doc["ability_scores_and_statistics"].update(overrides)
    foe = sheet(list(foe_mids), cl=cl, primary="Stamina")
    foe["ability_scores_and_statistics"]["hit_points"]["maximum"] = 1000
    bundles = [compile_character(doc, actor_id=ME, **({"reaction_plan": {"all": "ask"}} if ask_reactions else {})),
               compile_character(foe, actor_id=FOE)]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, [ME, FOE], {ME: "team:factory", FOE: "team:opponents"},
        {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}},
        combat.factory_arena("battlefield:factory_pillar_arena", include_retired=True), [ME], [FOE],
        control_modes={ME: "MANUAL", FOE: "MANUAL"}, match_seed="AUTO86",
        display_name="AUTO86 Flowers regression", maximum_rounds=20)["match_id"]
    while table.state(mid)["menu"]["actor_id"] != ME:
        assert act(table, mid, "end")["status"] == "COMMITTED"
    return combat, table, mid


# ================================================================================================================ small real-fight helpers
def _engine(combat, mid):
    return combat._load_session(mid).engine


def _square(candidate_) -> tuple[int, int]:
    x, y = candidate_.display_name.rsplit(" ", 1)[-1].split(",")
    return int(x), int(y)


def _commit_step(combat, table, mid, chosen):
    """Commit a step, declining any Reaction this fighter's own "Ask me" plan raises on the way (the other fighter
    walking out of its reach), so a test can move either fighter freely."""
    result = send(combat, table, mid, chosen)
    for _ in range(4):
        if result["status"] != "REACTION_REQUIRED":
            return result["status"]
        prompt = result["reaction"]
        if prompt.get("choice"):
            return result["status"]          # a real choice (a strike's damage type) is not this helper's to answer
        result = send(combat, table, mid, chosen, [{**prompt["context"], "selection": "DECLINE"}])
    return result["status"]


def end_turn(combat, table, mid):
    assert send(combat, table, mid, candidate(combat, mid, lambda c: c.kind.value == "END_TURN"))["status"] == "COMMITTED"


def failing_save(monkeypatch, roll=3):
    """Every saving throw this engine rolls is a failure (a printed save the creature fails)."""
    original = Gate4ControllerEngine._roll_save

    def roll_save(engine, *args, **kwargs):
        script(engine, [roll])
        return original(engine, *args, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, "_roll_save", roll_save)


def shape(combat, table, mid, label):
    assert send(combat, table, mid, candidate(combat, mid, lambda c: c.display_name == label))["status"] == "COMMITTED"


def cast(combat, table, mid, prefix):
    chosen = candidate(combat, mid, lambda c: c.display_name.startswith(prefix))
    assert send(combat, table, mid, chosen)["status"] == "COMMITTED", prefix
    return chosen


def at(combat, mid, action_name, x, y):
    """That action aimed at that square: "Fragrance at 3,6", never "Fragrance + Lingering Fragrance at 3,6"."""
    return candidate(combat, mid, lambda c: c.display_name.startswith(f"{action_name} at {x},{y}"))


def dart(combat, table, mid, answer="SLASHING"):
    """Make this character's Petal Dart, answering the printed damage-type question the way its owner would."""
    chosen = candidate(combat, mid, lambda c: c.display_name.startswith("Petal Dart"))
    result = send(combat, table, mid, chosen)
    if result["status"] == "REACTION_REQUIRED":
        assert result["reaction"]["context"]["reaction_source_id"].endswith("petal_dart_damage_type"), result["reaction"]
        answers = [{**result["reaction"]["context"], "selection": "USE", "option_ids": [answer]}]
        result = send(combat, table, mid, chosen, answers)
        if result["status"] == "REACTION_REQUIRED":
            assert result["reaction"]["choice"]["allow_decline"]
            result = send(combat, table, mid, chosen, [*answers, {**result["reaction"]["context"], "selection": "DECLINE"}])
    assert result["status"] == "COMMITTED", result
    return result


def _dart_advantage(engine, since=0):
    """The Advantage the engine installed on this character's own Petal Dart strikes after event ``since``."""
    return "ADVANTAGE" in [e.payload.get("value") for e in engine.events
                           if e.event_type == "MODIFIER_APPLIED" and e.payload.get("target_field") == "attack_mode"
                           and DART in str(e.payload.get("modifier_id")) and int(e.sequence) > int(since)]


def _fragrance_at_me(combat, table, mid):
    me = _engine(combat, mid).state.actors[ME]
    assert send(combat, table, mid, at(combat, mid, "Fragrance", me.position.x, me.position.y))["status"] == "COMMITTED"


def _fragrance_zone(engine):
    return next(z for z in engine.state.zones.values() if (z.trigger_profile or {}).get("name") == "Fragrance")


def _mirage_conditions(engine, actor):
    return [c for c in actor.conditions.values()
            if c.source_definition_id.endswith(f"{MIRAGE}#fragrant_mirage") and (c.data or {}).get("rule")]


# ================================================================================================================ Soporific Pollen
def test_soporific_pollen_gives_the_printed_drowsy_until_the_creature_s_own_next_turn(tmp_path, monkeypatch):
    """"Failed Save: Become Drowsy until the start of its next turn. While Drowsy: Speed is reduced by 10 feet; cannot
    take Reactions; has Disadvantage on Wisdom (Perception) checks." The typing used to hand out the three consequences
    with no condition at all, and the shared Drowsy condition it moved to printed the Dreams core list instead: a
    Concentration penalty this talent does not grant, whose expiry followed the caster, and a Perception disadvantage that
    was only words. This reads the three printed consequences off the creature after a real commit and a reload."""
    from combat import concentration, effect_endings
    from combat.typed_executor import check_modes, condition_rules
    from combat.typed_reactions import _can_react

    combat, table, mid = fight(tmp_path, [FRAGRANCE, POLLEN], dc=18)
    shape(combat, table, mid, "Shape Fragrance: Soporific Pollen")
    foe = _engine(combat, mid).state.actors[FOE]
    assert send(combat, table, mid, at(combat, mid, "Fragrance", foe.position.x, foe.position.y))["status"] == "COMMITTED"
    failing_save(monkeypatch)
    end_turn(combat, table, mid)

    engine = reload(tmp_path, mid)
    foe = engine.state.actors[FOE]
    drowsy = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.drowsy"]
    assert len(drowsy) == 1, "the failed Constitution save inside the Fragrance leaves no Drowsy on the creature"
    # While Drowsy, the three printed consequences, each one read by the engine and not only printed on the pill:
    assert engine._effective_speed(foe) == foe.speed_ft - 10, engine._effective_speed(foe)
    assert not _can_react(engine, foe) and any(rule.get("no_reactions") for rule in condition_rules(foe))
    assert check_modes(foe, "WIS", "Perception", engine=engine) == {"DISADVANTAGE"}
    # ... and nothing else: this talent does not print a Concentration penalty. That penalty would ride on the
    # Drowsy condition's own rule, which combat/concentration.py reads through condition_rule_instances, so check
    # the save modes the engine would actually use for this creature, not only the separate condition's absence.
    assert concentration.save_contributions(engine, foe) == set()
    assert not [c for c in foe.conditions.values() if c.condition_id == "condition:typed.concentration_mode"]
    label = str((drowsy[0].data or {}).get("label") or "")
    assert "Speed -10" in label and "no Reactions" in label and "Perception" in label  # the printed While Drowsy list
    assert "Concentration" not in label, label
    assert drowsy[0].expires_on == effect_endings.token("start", FOE, foe.turns_started + 1), drowsy[0].expires_on
    assert drowsy[0].source_actor_id == ME
    # the trigger is the area the caster made, not the talent row
    assert any(e.event_type == "PASSIVE_TRIGGERED" and (e.payload or {}).get("trigger") == "Soporific Pollen"
               for e in engine.events)
    # every consequence of that save is timed by the creature that failed it, not by the caster
    turn = effect_endings.token("start", FOE, foe.turns_started + 1)
    assert [c.condition_id for c in foe.conditions.values()
            if c.source_definition_id.endswith(FRAGRANCE) and c.expires_on != turn] == []
    # once it is out of the Fragrance no new save lands on it, and the Drowsy is gone when its next turn starts
    zone = _fragrance_zone(engine)
    cells = {(c.x, c.y) for c in zone.affected_cells}
    outside = [c for c in engine.legal_candidates()
               if c.display_name.startswith("Move to ") and _square(c) not in cells]
    assert _commit_step(combat, table, mid, outside[0]) == "COMMITTED"  # it walks out of the Fragrance
    engine = reload(tmp_path, mid)
    assert [c for c in engine.state.actors[FOE].conditions.values() if c.condition_id == "condition:typed.drowsy"]

    end_turn(combat, table, mid)                      # that creature's own turn ends
    while _engine(combat, mid).state.current_actor_id != FOE:
        end_turn(combat, table, mid)                  # ... and its next turn starts
    engine = reload(tmp_path, mid)
    assert not [c for c in engine.state.actors[FOE].conditions.values() if c.condition_id == "condition:typed.drowsy"]
    assert not [c for c in engine.state.actors[FOE].conditions.values() if c.condition_id == "condition:typed.concentration_mode"]


def test_a_fragrance_without_soporific_pollen_leaves_no_drowsy(tmp_path, monkeypatch):
    """The condition belongs to the talent: a plain Fragrance (or one shaped as another Fragrance talent) must not
    hand out Drowsy."""
    combat, table, mid = fight(tmp_path, [FRAGRANCE], dc=18)
    foe = _engine(combat, mid).state.actors[FOE]
    assert send(combat, table, mid, at(combat, mid, "Fragrance", foe.position.x, foe.position.y))["status"] == "COMMITTED"
    failing_save(monkeypatch)
    end_turn(combat, table, mid)

    engine = reload(tmp_path, mid)
    assert not any(c.condition_id == "condition:typed.drowsy" for c in engine.state.actors[FOE].conditions.values())


# ================================================================================================================ Petal Dart


def test_petal_dart_asks_the_owner_which_damage_type(tmp_path):
    """"Choose the damage type when attacking." The owner picks Slashing or Poison, the question names the ability, the
    strike and the creature it is made against, and the printed damage lands with the type they chose."""
    combat, table, mid = flowers_fight(tmp_path, [DART], dc=18, cl=17, technique_attack_bonus=30)
    foe = _engine(combat, mid).state.actors[FOE].display_name
    chosen = candidate(combat, mid, lambda c: c.display_name.startswith("Petal Dart"))
    result = send(combat, table, mid, chosen)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]
    assert prompt["context"]["reactor_id"] == ME
    assert [o["id"] for o in prompt["choice"]["options"]] == ["SLASHING", "POISON"]
    moment = prompt["moment"]
    assert "Petal Dart" in moment, moment
    assert foe in moment, moment  # the creature the strike is made against, by its display name
    assert "Slashing or Poison" not in moment  # the printed sentence is now the question, not a GM line
    answer = {**prompt["context"], "selection": "USE", "option_ids": ["POISON"]}
    bloom = send(combat, table, mid, chosen, [answer])["reaction"]
    assert bloom["choice"]["allow_decline"]
    plant = {**bloom["context"], "selection": "USE", "option_ids": ["Plant a Blossom"]}
    assert send(combat, table, mid, chosen, [answer, plant])["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    committed = [e.payload.get("damage_type") for e in engine.events if e.event_type == "DAMAGE_COMMITTED"]
    assert committed == ["POISON"], committed


def test_an_ai_owner_answers_the_damage_type_question_itself(tmp_path):
    """An AI fighter is asked nothing: it keeps the table's own automatic pick (the type that lands hardest), so its
    whole turn commits without a prompt and the printed choice is still resolved."""
    combat, table, mid = flowers_fight(tmp_path, [DART], dc=18, cl=17, technique_attack_bonus=30)
    combat.set_controller_mode(mid, actor_id=ME, controller_mode="LOCAL_AUTO")
    result = send(combat, table, mid, candidate(combat, mid, lambda c: c.display_name.startswith("Petal Dart")), auto=True)
    assert result["status"] == "COMMITTED", result
    engine = reload(tmp_path, mid)
    committed = [e.payload.get("damage_type") for e in engine.events if e.event_type == "DAMAGE_COMMITTED"]
    assert committed and set(committed) <= {"SLASHING", "POISON"}, committed


# ================================================================================================================ Fragrant Mirage


def test_fragrant_mirage_is_never_read_from_another_fighters_talents(tmp_path):
    """The catalog holds every fighter's bundles, so the talent has to be read from the caster's own rows: the Petal
    Dart user inside its own Fragrance gets nothing from the Mirage the *other* fighter is wearing."""
    combat, table, mid = flowers_fight(tmp_path, [DART, FRAGRANCE], dc=18, technique_attack_bonus=30,
                                       foe_mids=[MIRAGE], ask_reactions=False, foe_at=(6, 6))
    _fragrance_at_me(combat, table, mid)
    end_turn(combat, table, mid)
    cast(combat, table, mid, "Fragrant Mirage")       # the other fighter's own Bonus Action, on its own turn
    engine = reload(tmp_path, mid)
    assert _mirage_conditions(engine, engine.state.actors[FOE])
    assert not _mirage_conditions(engine, engine.state.actors[ME])

    end_turn(combat, table, mid)
    mark = reload(tmp_path, mid).state.event_sequence
    dart(combat, table, mid)
    assert not _dart_advantage(reload(tmp_path, mid), mark), "another fighter's Fragrant Mirage granted the Advantage"


# ================================================================================================================ Lingering Fragrance
def test_the_augmented_fragrance_costs_2_cp_and_stands_for_its_own_minute(tmp_path):
    """The Lingering Fragrance augment (+2 CP, removes Concentration) ends the concentration it was cast under. The
    augmented Fragrance is its own action: 2 CP is paid, its area stands for the printed 1 minute and is not tied to Concentration."""
    combat, table, mid = fight(tmp_path, [FRAGRANCE], dc=18)
    me = _engine(combat, mid).state.actors[ME]
    created = at(combat, mid, "Fragrance + Lingering Fragrance", me.position.x, me.position.y)
    assert send(combat, table, mid, created)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    zone = _fragrance_zone(engine)
    assert not zone.concentration_link and zone.duration_rounds == 10  # the printed minute, no Concentration
    assert engine.state.actors[ME].resources[STAMINA] == 30 - 2      # the printed 2 CP

    # the same Fragrance without the augment: the printed Concentration, up to 1 minute
    plain = tmp_path / "plain"
    plain.mkdir()
    combat2, table2, mid2 = fight(plain, [FRAGRANCE], dc=18)
    me2 = _engine(combat2, mid2).state.actors[ME]
    assert send(combat2, table2, mid2, at(combat2, mid2, "Fragrance", me2.position.x, me2.position.y))["status"] == "COMMITTED"
    zone2 = _fragrance_zone(reload(plain, mid2))
    assert zone2.concentration_link and zone2.duration_rounds == 10
    assert reload(plain, mid2).state.actors[ME].resources[STAMINA] == 30


def test_the_printed_fragrance_options_are_buttons_not_reminder_lines():
    """The printed Fragrance options each carry their own button and cost, so no Flowers reminder line has to say so
    again -- in particular the 2 CP augment, which used to be a reminder (review finding 4). Asserted on the compiled
    buttons: every option talent in the sheet reaches the action catalog under its own name."""
    from tests.h1_support import mechanics as all_mechanics

    document = compile_character(sheet([FRAGRANCE, POLLEN, DART, MIRAGE], cl=18, dc=100,
                                       primary="Stamina", score=18), actor_id=ME)
    names = [a["display_name"] for a in document["action_catalog"]]
    assert "Fragrance + Lingering Fragrance" in names
    for option in (DART, f"{MIRAGE}#fragrant_mirage"):
        label = all_mechanics()[option]["name"].split(":", 1)[0]
        assert any(label in name for name in names), f"{option}: no button carries {label!r}: {names}"


# ================================================================================================================ the printed CL table, and two lines that are never the GM's
def test_thousand_petal_storm_deals_its_cultivation_level_damage(tmp_path, monkeypatch):
    """| Cultivation Level | Damage | 10-14 | 10d8; 15-20 | 13d8." The CL table is the engine's own dice_by_cl, which is
    why the printed restatement of it is no longer a GM line: at CL 17 the storm rolls 13d8."""
    combat, table, mid = flowers_fight(tmp_path, [STORM], dc=18, cl=17)
    failing_save(monkeypatch)
    foe = _engine(combat, mid).state.actors[FOE]
    chosen = candidate(combat, mid, lambda c: c.display_name.startswith("Thousand-Petal Storm")
                       and f"at {foe.position.x},{foe.position.y}" in c.display_name)
    assert send(combat, table, mid, chosen)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    rolled = [e.payload.get("expression") for e in engine.events if e.event_type == "DAMAGE_ROLLED"]
    assert [text for text in rolled if text and "13d8" in text], rolled




def test_authored_layout_is_projected_on_cold_table_read(tmp_path):
    from combat.tabletop_service import TabletopService

    match = tmp_path / 'matches' / 'wall-run'
    match.mkdir(parents=True)
    rows = [{'id': i, 'kind': 'wall_section', 'x': 3, 'y': i + 2} for i in range(3)]
    arena = {'tabletop': {'scale': 100, 'walls': []}, 'map_objects': rows}
    path = match / 'Arena_Battlefield.json'
    original = json.dumps(arena)
    path.write_text(original)
    # Fresh services read the immutable authored layout, not surviving engine objects.
    for _ in range(2):
        service = TabletopService(SimpleNamespace(_match_dir=lambda _: match), tmp_path)
        assert service._map_section('wall-run')['objects'] == rows
    assert path.read_text() == original
