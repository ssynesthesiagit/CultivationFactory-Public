"""AUTO89f1 -- the Court of the Crawling Fever and Spreading Infection, proved at the table.

CRAWLFEVER-BIBLE1 (2026-12-02) moved the Court to the pinned Bible
(``authority/bible/02_aspects_of_the_dao/18_disease.md``, \"Court of the Crawling Fever\"), which prints two lines:

    Allies:  Advantage vs Disease, Resistance to Poison/Necrotic, and Immunity to your tokens and Disease zones.
    Enemies: Sfhwarhf turn erubuy gbyf (Cncwbpdyyaro) or bhwm 3d8 Nlsusrga/Pgihuv/Pbsplnh, ehio 1 Cgutsuvap
             Tyrld, and fvplly Sbprhsas (oyey hciaue on cbaumlm).

The older text this file was written against asked the maker which allies join, limited the Resistance to damage
\"caused by Disease talents\", let allies shed a token, and had the enemy's failed save pick one result from a list.
None of that is in the Bible, so the assertions that encoded it now assert the Bible rule:

1. nobody is asked anything: every ally of the maker standing in the aura has the benefits, and the maker (the
   Bible's bare \"Allies\") does not;
2. the Resistance is to all Poison and Necrotic damage, whatever dealt it;
3. the numbers are asserted through the engine's own damage commit (``combat.typed_reactions.defend``) and through
   real Hit Points lost in a real fight, for allies inside the aura, an ally that walks out and the maker;
4. an enemy that starts its turn inside saves: 3d8 of one of the three types, one Contagion Token and Sickened on
   a failure, half the damage and nothing else on a success;
5. Spreading Infection's \"You choose whether this talent can affect your allies\" is answered by the player through
   the real table prompt, and the printed Reaction and 2 CP are really spent (or really not, when declined).

The table fights here are real ``CombatService`` + ``TabletopService`` matches from real compiled Factory sheets,
and the Court is raised through the table's own menu -- never by poking the engine.
"""

from __future__ import annotations

import json

from combat.ext import disease
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet

SOW = "DISEASE_BASE_SOW_THE_FEVER_SEED"
COURT = "tianxia.talent.disease.court_of_the_crawling_fever"
SPREADING = "tianxia.talent.disease.spreading_infection"
SOUL_ARMOR = "tianxia.path.spirit_awakening.feature.soul_armor"  # a passive printed Resistance to Psychic damage
WITHERING = "TAL_DEATH_WITHERING_HAND"  # Death: Necrotic damage only, no Disease in its provenance
# The retired "allies you choose" question. The Bible's Court asks nothing, so no prompt may carry this id.
COURT_CHOICE = "choice:needle.disease_court_allies"
SICKENED = "condition:typed.sickened"
CRAWLING_KEY = disease.CRAWLING
SPREADING_CHOICE = "choice:needle.disease_spreading"

WARDEN, ALLY, OUTSIDER, FOE, MARK = ("actor:factory.f1-" + n for n in ("warden", "ally", "outsider", "foe", "mark"))
TEAMS = {WARDEN: "team:factory", ALLY: "team:factory", OUTSIDER: "team:factory",
         FOE: "team:pestilence", MARK: "team:pestilence"}
# ALLY and OUTSIDER both start inside the Warden's 30-foot aura (10 and 25 feet away), and the Foe is close
# enough for the Warden's ranged Sow the Fever Seed.
PLACES = {WARDEN: {"x": 2, "y": 6}, ALLY: {"x": 4, "y": 6}, OUTSIDER: {"x": 7, "y": 6},
          FOE: {"x": 6, "y": 6}, MARK: {"x": 6, "y": 8}}
FAR = {WARDEN: {"x": 2, "y": 6}, ALLY: {"x": 14, "y": 6}, OUTSIDER: {"x": 15, "y": 6},
       FOE: {"x": 17, "y": 6}, MARK: {"x": 17, "y": 8}}
# The Foe bears the fever, so for Spreading Infection the Foe sits between one ally and one enemy.
NEARBY = {WARDEN: {"x": 2, "y": 6}, ALLY: {"x": 4, "y": 6}, OUTSIDER: {"x": 7, "y": 6},
          FOE: {"x": 5, "y": 6}, MARK: {"x": 6, "y": 6}}
SEED = "AUTO89F1-COURT"


def _mechanics():
    from combat import factory_compiler

    return json.loads(factory_compiler.TYPED_AUTHORITY.read_bytes())["mechanics"]


def _disease_bases():
    sphere = _mechanics()[SOW]["sphere_id"]
    return [k for k, m in _mechanics().items() if m.get("sphere_id") == sphere and m.get("kind") == "base_ability"]


def _bundle(mids, actor_id, name, *, no_base=False, attack_bonus=None, armor_class=None, con_score=None):
    doc = sheet(list(mids), cl=12, dc=16)
    doc["identity"]["display_name"] = name
    stats = doc["ability_scores_and_statistics"]
    if con_score is not None:
        con = next(a for a in stats["abilities"] if a["ability"] == "CON")
        con.update(score=con_score, modifier=(con_score - 10) // 2)
    stats["hit_points"] = {"maximum": 200}
    stats["primary_resource"]["maximum"] = 40
    if attack_bonus is not None:
        stats["technique_attack_bonus"] = attack_bonus
    if armor_class is not None:
        stats["armor_class"]["base_value"] = armor_class
    if no_base:
        doc.get("spheres_and_talents", {}).pop("automatic_sphere_component_record_ids", None)
    return compile_character(doc, actor_id=actor_id)


def _roster(*, wither=False, spreading=False, foe_disease=False, ask_me=False, foe_wither=False):
    warden = _bundle([*_disease_bases(), SOW, COURT, *( [WITHERING] if wither else [] ),
                      *( [SPREADING] if spreading else [] )], WARDEN, "Fever Warden", attack_bonus=100)
    if ask_me:  # the sheet's Reactions setting "Ask me": the player answers this character's own prompts
        warden["reaction_plan"] = {**warden["reaction_plan"], "mode": "ask", "ask": True}
    return [
        warden,
        _bundle([SOUL_ARMOR], ALLY, "Fever Ally", no_base=True, armor_class=2),
        _bundle([], OUTSIDER, "Second Ally", no_base=True, armor_class=2),
        _bundle([*_disease_bases(), SOW, *( [COURT] if foe_disease else [] ), *( [WITHERING] if foe_wither else [] )],
                FOE, "Bloat", attack_bonus=100),
        _bundle([], MARK, "Wasting Hand", no_base=True, armor_class=2),
    ]


def _start(root, bundles, *, positions=None, maker_mode="MANUAL"):
    combat = CombatService(ROOT, root)
    table = TabletopService(combat, root)
    mid = combat._finish_factory_match(
        bundles, list(TEAMS), TEAMS, positions or PLACES,
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"],
        [WARDEN], [FOE, MARK], control_modes={WARDEN: maker_mode, **{a: "MANUAL" for a in (ALLY, OUTSIDER, FOE, MARK)}},
        match_seed=SEED, display_name="AUTO89f1 Court", maximum_rounds=20)["match_id"]
    return combat, table, mid


def _fight(root, **kw):
    positions = kw.pop("positions", None)
    maker_mode = kw.pop("maker_mode", "MANUAL")
    return _start(root, _roster(**kw), positions=positions, maker_mode=maker_mode)


# -------------------------------------------------------------------------------------------------------- table helpers
def _options(prompt):
    return [row["id"] for row in (prompt.get("choice") or {}).get("options") or []]


def _labels(prompt):
    return [row["label"] for row in (prompt.get("choice") or {}).get("options") or []]


def _answer_to(prompt, choose):
    picked = choose(prompt)
    return {**prompt["context"], "selection": "DECLINE" if picked is None else "USE", "option_ids": list(picked or [])}


def _step(table, mid, state, candidate_id, answer):
    """Commit one table action, answering whatever it asks with ``answer(prompt) -> option ids or None``."""
    menu = state["menu"]
    answers, prompts = [], []
    for _ in range(14):
        result = table.act(mid, candidate_id, menu["decision_id"], menu["state_version"], state["last_sequence"], answers)
        if result["status"] != "REACTION_REQUIRED":
            assert result["status"] == "COMMITTED", result
            return prompts
        prompt = result["reaction"]
        prompts.append(prompt)
        answers.append(_answer_to(prompt, answer))
    raise AssertionError("one action asked more questions than it can")


def _end_turn(table, mid, state, answer=lambda prompt: None):
    menu = state["menu"]
    return _step(table, mid, state, menu["end_turn"], answer)


def _turn_of(table, mid, actor, answer=lambda prompt: None, limit=12):
    for _ in range(limit):
        state = table.state(mid)
        if state["menu"]["actor_id"] == actor:
            return state
        _end_turn(table, mid, state, answer)
    raise AssertionError(f"{actor} never came up")


def _use(table, mid, label, answer=lambda prompt: None, state=None):
    """Commit the menu entry whose label contains ``label``."""
    state = state or table.state(mid)
    group = next((g for g in state["menu"]["actions"] if label in g["label"]), None)
    assert group is not None, (label, [g["label"] for g in state["menu"]["actions"]])
    return _step(table, mid, state, group["options"][0]["candidate_id"], answer)


def _court_questions(prompts):
    """The retired "allies you choose" question among these prompts. The Bible's Court names no choice at all
    (18_disease.md, "Allies: ..."), so this is empty wherever the Court is raised or an enemy's turn starts in it."""
    return [p for p in prompts if p["context"]["reaction_source_id"] == COURT_CHOICE
            or "joins your Court" in json.dumps(p)]


def _raise_court(table, mid, *, state=None):
    """The maker raises the Court through the table's own menu. Returns every question the table put while it did
    (each one passed), so a caller can assert the Court itself asked nothing."""
    return _use(table, mid, "Court of the Crawling Fever", lambda prompt: None, state)


def _session(combat, mid):
    """A fresh service reading the committed fight back off disk -- the persistence half of the change."""
    return CombatService(ROOT, combat.userdata_root)._load_session(mid)


def _engine(combat, mid):
    return _session(combat, mid).engine


def _court_zone(engine):
    zone = next((z for z in disease._zones_of(engine, disease.CRAWLING) if z.owner_id == WARDEN), None)
    assert zone is not None, "the Court of the Crawling Fever was never raised"
    return zone


def _defend(engine, target, amount, damage_type, source_id, source_actor):
    """The engine's own damage commit, on a real reloaded fight: what a Factory fighter actually takes."""
    from combat import typed_reactions

    return typed_reactions.defend(engine, engine.state.actors[target], amount, damage_type, source_id, source_actor)


def _own_action(engine, actor_id, endswith):
    """The creature's own compiled catalog action id (actor-qualified, not a bare mechanic id)."""
    return next(a for a in engine.state.actors[actor_id].action_ids if a.endswith(endswith))


# -------------------------------------------------------------------------------------------------------- the Bible's allies: everyone in the aura, nobody asked
def test_the_court_asks_its_maker_nothing_and_covers_every_ally_in_the_aura(tmp_path):
    """Bible, 18_disease.md, Court of the Crawling Fever: "Allies: Advantage vs Disease, Resistance to
    Poison/Necrotic, and Immunity to your tokens and Disease zones." No ally is chosen, so the maker is asked
    nothing, and both allies standing in the aura have the benefits after the table's commit and a reload.

    The bug this catches: a Court that still stops the table to ask which allies join, or that leaves an ally in
    the aura without the printed benefits."""
    combat, table, mid = _fight(tmp_path)
    prompts = _raise_court(table, mid, state=_turn_of(table, mid, WARDEN))
    assert _court_questions(prompts) == [], prompts

    engine = _engine(combat, mid)
    _court_zone(engine)  # the aura is really up
    assert disease.court_covers(engine, engine.state.actors[ALLY]) is True
    assert disease.court_covers(engine, engine.state.actors[OUTSIDER]) is True  # in the aura, so covered: nobody chooses
    # the Bible line is headed "Allies": the maker is not its own ally, so the Court gives the maker nothing
    assert disease.court_covers(engine, engine.state.actors[WARDEN]) is False
    assert disease.court_covers(engine, engine.state.actors[FOE]) is False  # an enemy in the aura is never covered
    # "Advantage vs Disease" for the allies, read through the same gate the save hook uses
    assert disease._sheltered(engine, engine.state.actors[ALLY]) is True
    assert disease._sheltered(engine, engine.state.actors[OUTSIDER]) is True
    assert disease._sheltered(engine, engine.state.actors[WARDEN]) is False
    # the aura carries no stored answer: there is no question to answer
    assert "court_allies" not in (_court_zone(engine).trigger_profile or {}), _court_zone(engine).trigger_profile
    assert _session(combat, mid).verify()["status"] == "PASS"


def _begin_turn(engine, actor_id):
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    engine.state.current_actor_id = actor_id
    engine._system_start_turn()


def _driven_court(*, save_dc, foe_con=None):
    """The Court raised on a bare engine with nobody to ask, with its Save DC set so the enemy's result is certain.

    A save has no automatic failure on a 1 (``combat/typed_executor.py`` ``_save_each``), so DC 40 is always
    failed and DC 1 is always made by a creature with a positive Constitution save."""
    from combat.gate2_runtime_models import ActionIntent
    from combat.gate4_engine import Gate4ControllerEngine

    bundles = (_bundle([*_disease_bases(), SOW, COURT], WARDEN, "Fever Warden"),
               _bundle([SOUL_ARMOR], ALLY, "Fever Ally", no_base=True, armor_class=2),
               _bundle([], OUTSIDER, "Second Ally", no_base=True, armor_class=2),
               _bundle([], FOE, "Bloat", no_base=True, con_score=foe_con),
               _bundle([], MARK, "Wasting Hand", no_base=True))
    engine = Gate4ControllerEngine(ROOT, match_seed=SEED, typed_bundles=bundles,
                                   roster_setup={"primary_actor_ids": list(TEAMS), "team_by_actor": TEAMS,
                                                 "starting_positions": PLACES,
                                                 "arena_id": "battlefield:map.builtin-sect-trial-platform"})
    _begin_turn(engine, WARDEN)
    warden = engine.state.actors[WARDEN]
    warden.action_available = warden.bonus_action_available = warden.reaction_available = True
    warden.resources["resource:core.qi"] = 30
    candidate = next(c for c in engine.legal_candidates() if c.display_name == "Court of the Crawling Fever"
                     and c.actor_id == WARDEN)
    assert getattr(engine, "_gate4_reaction_provider", None) is None, "this fight must have nobody to ask"
    engine.execute_intent(ActionIntent(intent_id="auto-court", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=WARDEN, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
    zone = next(z for z in disease._zones_of(engine, CRAWLING_KEY) if z.owner_id == WARDEN)
    zone.trigger_profile["numbers"]["save_dc"] = save_dc
    return engine


def _court_damage_on_the_foe(engine, start):
    """The one damage roll and the one damage commit the Foe took since event ``start``."""
    rolls = [e for e in engine.events[start:] if e.event_type == "DAMAGE_ROLLED" and FOE in e.target_ids]
    hits = [e for e in engine.events[start:] if e.event_type == "DAMAGE_COMMITTED" and FOE in e.target_ids]
    assert len(rolls) == 1 and len(hits) == 1, ([e.payload for e in rolls], [e.payload for e in hits])
    return rolls[0].payload, hits[0].payload


def test_a_maker_with_nobody_to_answer_takes_every_ally_in_reach():
    """On the bare engine, where nobody can be asked: the Court covers every ally standing in it. The Bible's
    "Allies:" names no choice (18_disease.md, Court of the Crawling Fever), so there is no automatic answer to
    store either, and the maker is not counted among its own allies."""
    engine = _driven_court(save_dc=40)
    zone = next(z for z in disease._zones_of(engine, CRAWLING_KEY) if z.owner_id == WARDEN)
    assert "court_allies" not in (zone.trigger_profile or {}), zone.trigger_profile
    assert disease.court_covers(engine, engine.state.actors[ALLY]) is True
    assert disease.court_covers(engine, engine.state.actors[OUTSIDER]) is True
    assert disease.court_covers(engine, engine.state.actors[WARDEN]) is False


def test_an_enemy_that_fails_the_courts_save_takes_3d8_gains_one_token_and_is_sickened():
    """Bible, 18_disease.md, Court of the Crawling Fever: "Enemies: Starting turn inside save (Constitution) or take
    3d8 Necrotic/Poison/Psychic, gain 1 Contagion Token, and become Sickened". All three land on one failed save.

    The bug this catches: the older choose-one result, where a failed save gave only one of the three (2d8
    Necrotic unless the maker had picked another), so the enemy never took the printed damage, the token and
    Sickened together."""
    engine = _driven_court(save_dc=40)
    warden, foe = engine.state.actors[WARDEN], engine.state.actors[FOE]
    assert disease.tokens(engine, warden, foe) == 0  # raising the Court itself does nothing to the enemy
    assert not any(c.condition_id == SICKENED for c in foe.conditions.values())
    hp_before, start = foe.current_hp, len(engine.events)

    _begin_turn(engine, FOE)  # the Foe starts its turn 20 feet from the maker, inside the 30-foot aura

    roll, hit = _court_damage_on_the_foe(engine, start)
    assert len(roll["dice"]) == 3 and all(1 <= int(die) <= 8 for die in roll["dice"]), roll  # 3d8
    assert int(roll["total"]) == sum(int(die) for die in roll["dice"]), roll  # the dice alone, nothing added
    assert hit["damage_type"] in {"NECROTIC", "POISON", "PSYCHIC"}, hit
    assert int(hit["hp_damage"]) == int(roll["total"]), (roll, hit)  # a failed save takes all of it
    assert hp_before - foe.current_hp == int(roll["total"]), (hp_before, foe.current_hp, roll)
    assert disease.tokens(engine, warden, foe) == 1  # "gain 1 Contagion Token"
    sickened = [c for c in foe.conditions.values() if c.condition_id == SICKENED]
    assert len(sickened) == 1 and sickened[0].source_actor_id == WARDEN, foe.conditions
    # Bible, Core Disease Rules: Sickened lasts "until the start of your next turn unless stated otherwise", and
    # the Court states nothing else, so it ends as its maker's next turn starts.
    assert sickened[0].expires_on == "START_OF_SOURCE_NEXT_TURN", sickened[0]
    _begin_turn(engine, WARDEN)
    assert not any(c.condition_id == SICKENED for c in foe.conditions.values()), foe.conditions


def test_an_enemy_that_saves_against_the_court_takes_half_damage_and_nothing_else():
    """Bible, 18_disease.md, Court of the Crawling Fever: "(half damage on success)". A made save halves the 3d8
    and gives neither the Contagion Token nor Sickened.

    The bug this catches: the older success result (healing reduced by the maker's Proficiency Bonus, no damage),
    or a success that still hands out the failure's token or Sickened."""
    engine = _driven_court(save_dc=1, foe_con=30)
    warden, foe = engine.state.actors[WARDEN], engine.state.actors[FOE]
    hp_before, start = foe.current_hp, len(engine.events)

    _begin_turn(engine, FOE)

    roll, hit = _court_damage_on_the_foe(engine, start)
    assert len(roll["dice"]) == 3 and all(1 <= int(die) <= 8 for die in roll["dice"]), roll
    assert hit["damage_type"] in {"NECROTIC", "POISON", "PSYCHIC"}, hit
    assert int(hit["hp_damage"]) == int(roll["total"]) // 2, (roll, hit)  # half, rounded down
    assert hp_before - foe.current_hp == int(roll["total"]) // 2, (hp_before, foe.current_hp, roll)
    assert disease.tokens(engine, warden, foe) == 0
    assert not any(c.condition_id == SICKENED for c in foe.conditions.values()), foe.conditions


def test_the_court_tests_only_enemies_and_never_its_makers_allies():
    """"Enemies: Starting turn inside save ...": an ally that starts its turn in the aura is not tested, takes
    nothing and gains no token. The bug this catches: the enemy save reaching the maker's own side."""
    engine = _driven_court(save_dc=40)
    warden, ally = engine.state.actors[WARDEN], engine.state.actors[ALLY]
    hp_before, start = ally.current_hp, len(engine.events)
    _begin_turn(engine, ALLY)
    assert ally.current_hp == hp_before
    assert not any(e.event_type in ("DAMAGE_ROLLED", "DAMAGE_COMMITTED") and ALLY in e.target_ids
                   for e in engine.events[start:])
    assert disease.tokens(engine, warden, ally) == 0
    assert not any(c.condition_id == SICKENED for c in ally.conditions.values()), ally.conditions


def test_an_ally_in_the_court_is_immune_to_its_makers_contagion_tokens():
    """Bible, 18_disease.md, Court of the Crawling Fever: "Allies: ... Immunity to your tokens". The maker's
    Contagion Token is not placed on an ally standing in the aura, is placed on an enemy standing in it, and is
    placed on that same ally once it has left the aura.

    The bug this catches: the maker's own tokens landing on the allies the Court is meant to keep clean."""
    from combat import zones
    from combat.gate2_runtime_models import Position

    engine = _driven_court(save_dc=40)
    warden = engine.state.actors[WARDEN]
    ally, mark = engine.state.actors[ALLY], engine.state.actors[MARK]
    source = _own_action(engine, WARDEN, SOW)
    assert disease.add_tokens(engine, warden, ally, 1, source) is False
    assert disease.tokens(engine, warden, ally) == 0
    assert disease.add_tokens(engine, warden, mark, 1, source) is True  # an enemy in the same aura is not immune
    assert disease.tokens(engine, warden, mark) == 1
    ally.position = Position(x=18, y=6)  # 80 feet from the maker: out of the 30-foot aura
    zones.sync_inside(engine, "test:walks_out")
    assert disease.court_covers(engine, ally) is False
    assert disease.add_tokens(engine, warden, ally, 1, source) is True
    assert disease.tokens(engine, warden, ally) == 1


def test_the_court_has_no_crawling_fever_choice_buttons():
    """The Bible's Court has no "choose one" result, so its owner's sheet compiles no "Crawling Fever: ..." setting
    button; the Court itself is still there to use.

    The bug this catches: a leftover choice button that sets a result the Court no longer reads."""
    bundle = _bundle([*_disease_bases(), SOW, COURT], WARDEN, "Fever Warden")
    names = [str(row["display_name"]) for row in bundle["action_catalog"]]
    assert "Court of the Crawling Fever" in names, names
    assert not [name for name in names if name.startswith("Crawling Fever")], names


def test_an_ask_me_maker_is_asked_nothing_for_its_court_either(tmp_path):
    """Ask me puts a character's own choices to its player. The Bible's Court has no choice to put (18_disease.md,
    "Allies: ..."), so even an Ask-me maker raises it without a question and both allies in the aura are covered."""
    combat, table, mid = _fight(tmp_path, ask_me=True)
    prompts = _raise_court(table, mid, state=_turn_of(table, mid, WARDEN))
    assert _court_questions(prompts) == [], prompts
    engine = _engine(combat, mid)
    assert disease.court_covers(engine, engine.state.actors[ALLY]) is True
    assert disease.court_covers(engine, engine.state.actors[OUTSIDER]) is True


def test_a_maker_with_no_ally_in_reach_is_asked_nothing_and_covers_nobody(tmp_path):
    """Inert when the aura is empty: no prompt, nobody covered, no stray state."""
    combat, table, mid = _fight(tmp_path, positions=FAR)
    prompts = _raise_court(table, mid, state=_turn_of(table, mid, WARDEN))
    assert _court_questions(prompts) == [], prompts
    engine = _engine(combat, mid)
    assert "court_allies" not in (_court_zone(engine).trigger_profile or {}), _court_zone(engine).trigger_profile
    assert disease.court_covers(engine, engine.state.actors[WARDEN]) is False  # the maker is not its own ally
    assert disease.court_covers(engine, engine.state.actors[ALLY]) is False    # 60 feet away, outside the aura


# -------------------------------------------------------------------------------------------------------- the Bible's Resistance: all Poison and Necrotic
def test_the_resistance_covers_poison_and_necrotic_whatever_dealt_them(tmp_path):
    """Bible, 18_disease.md, Court of the Crawling Fever: "Allies: ... Resistance to Poison/Necrotic". The line
    names two damage types and no source, so a Death talent's Necrotic damage is halved on an ally in the aura
    exactly as Sow the Fever Seed's is. The older text limited it to damage "caused by Disease talents"."""
    combat, table, mid = _fight(tmp_path, wither=True)
    _raise_court(table, mid, state=_turn_of(table, mid, WARDEN))
    engine = _engine(combat, mid)
    sow = _own_action(engine, WARDEN, SOW)
    withering = _own_action(engine, WARDEN, WITHERING)
    assert withering in engine.state.actors[WARDEN].action_ids

    assert _defend(engine, ALLY, 12, "NECROTIC", sow, WARDEN) == 6      # a Disease talent
    assert _defend(engine, ALLY, 12, "POISON", sow, WARDEN) == 6
    assert _defend(engine, ALLY, 12, "NECROTIC", withering, WARDEN) == 6  # a Death talent: the Bible names no source
    assert _defend(engine, ALLY, 12, "POISON", withering, WARDEN) == 6
    # the Bible line is headed "Allies": the maker is not its own ally and takes both in full
    assert _defend(engine, WARDEN, 12, "NECROTIC", sow, WARDEN) == 12
    assert _defend(engine, WARDEN, 12, "NECROTIC", withering, WARDEN) == 12
    # Psychic is not one of the two printed damage types (the Ally's own printed Soul Armor halves it)
    assert _defend(engine, ALLY, 12, "PSYCHIC", sow, WARDEN) == 6
    assert _defend(engine, OUTSIDER, 12, "PSYCHIC", sow, WARDEN) == 12  # no Soul Armor, and no Court Resistance to it


def test_an_ally_in_the_court_resists_poison_from_a_source_that_is_not_disease(tmp_path):
    """Bible, 18_disease.md, Court of the Crawling Fever: "Allies: ... Resistance to Poison/Necrotic" -- on real
    Hit Points. An enemy commits a real Poison packet under its own Death talent (no Disease anywhere in its
    provenance), and the ally standing in the Court loses half of it.

    The bug this catches: a Resistance that still asks where the damage came from, so an ordinary enemy's Poison
    lands in full on an ally the Court is meant to protect."""
    combat, table, mid = _fight(tmp_path, foe_wither=True)
    _raise_court(table, mid, state=_turn_of(table, mid, WARDEN))
    engine = _engine(combat, mid)
    withering = _own_action(engine, FOE, WITHERING)
    assert disease._names_disease(withering) is False, withering  # the module's own reading: not a Disease ability
    for victim in (ALLY, OUTSIDER):
        before = engine.state.actors[victim].current_hp
        start = len(engine.events)
        engine._commit_damage(engine.state.actors[victim], 14, "POISON", withering, FOE, None, reaction_depth=0)
        hit = next(e for e in engine.events[start:] if e.event_type == "DAMAGE_COMMITTED" and victim in e.target_ids)
        assert hit.payload["damage_type"] == "POISON", hit.payload
        assert hit.payload["hp_damage"] == 7, (victim, hit.payload)
        assert before - engine.state.actors[victim].current_hp == 7, (victim, before)


def test_every_ally_in_the_aura_is_covered_and_one_that_walks_out_is_not(tmp_path):
    """The Bible's only scope is the aura: an ally standing in it has the Resistance without being chosen, and
    loses it on leaving (18_disease.md, Court of the Crawling Fever: "Area: 30-ft aura", "Allies: ...")."""
    combat, table, mid = _fight(tmp_path)
    _raise_court(table, mid, state=_turn_of(table, mid, WARDEN))
    engine = _engine(combat, mid)
    sow = _own_action(engine, WARDEN, SOW)

    assert _defend(engine, ALLY, 12, "NECROTIC", sow, WARDEN) == 6      # standing in the aura
    assert _defend(engine, OUTSIDER, 12, "NECROTIC", sow, WARDEN) == 6  # standing in the aura: nobody chooses
    # an ally that has walked out of the 30-foot aura is no longer covered
    from combat import zones
    from combat.gate2_runtime_models import Position

    engine.state.actors[OUTSIDER].position = Position(x=18, y=6)
    zones.sync_inside(engine, "test:walks_out")  # what the engine runs after any real move
    assert disease.court_covers(engine, engine.state.actors[OUTSIDER]) is False
    assert _defend(engine, OUTSIDER, 12, "NECROTIC", sow, WARDEN) == 12


def test_the_resistance_is_off_without_the_court(tmp_path):
    """Inert for everyone else: no Court, nothing."""
    combat, table, mid = _fight(tmp_path, wither=True)
    engine = _engine(combat, mid)  # the Court is never raised in this fight
    sow = _own_action(engine, WARDEN, SOW)
    withering = _own_action(engine, WARDEN, WITHERING)
    assert not any(z.owner_id == WARDEN for z in disease._zones_of(engine, disease.CRAWLING))
    assert _defend(engine, ALLY, 12, "NECROTIC", sow, WARDEN) == 12
    assert _defend(engine, WARDEN, 12, "POISON", sow, WARDEN) == 12
    assert _defend(engine, ALLY, 12, "NECROTIC", withering, WARDEN) == 12


# -------------------------------------------------------------------------------------------------------- finding 3: real Hit Points, real service
def _fight_with_court(root):
    combat, table, mid = _fight(root)
    prompts = _raise_court(table, mid, state=_turn_of(table, mid, WARDEN))
    assert _court_questions(prompts) == [], prompts
    engine = _engine(combat, mid)
    _court_zone(engine)
    return combat, mid, engine


def test_every_ally_in_the_aura_loses_half_of_real_necrotic_damage_in_a_real_fight(tmp_path):
    """The numbers above, as Hit Points and as recorded events. The enemy Foe commits a real Necrotic damage
    packet under its own compiled Sow the Fever Seed (the same ``_commit_damage`` the typed executor deals
    through), and both allies standing in the Warden's aura take half what the packet carried: the Bible's
    "Allies:" line chooses nobody (18_disease.md, Court of the Crawling Fever), so the Second Ally is covered
    exactly as the first is."""
    combat, mid, engine = _fight_with_court(tmp_path / "covered")
    sow = _own_action(engine, FOE, SOW)
    assert sow in engine.state.actors[FOE].action_ids
    for victim, expected_factor in ((ALLY, 0.5), (OUTSIDER, 0.5)):
        start = len(engine.events)
        engine._commit_damage(engine.state.actors[victim], 14, "NECROTIC", sow, FOE, None, reaction_depth=0)
        hit = next(e for e in engine.events[start:] if e.event_type == "DAMAGE_COMMITTED" and victim in e.target_ids)
        assert hit.payload["damage_type"] == "NECROTIC", hit.payload
        assert hit.payload["hp_damage"] == int(14 * expected_factor), (victim, hit.payload)
        assert engine.state.actors[victim].maximum_hp - engine.state.actors[victim].current_hp ==             sum(int(e.payload["hp_damage"]) for e in engine.events[start:]
                if e.event_type == "DAMAGE_COMMITTED" and victim in e.target_ids), victim


def test_the_court_maker_takes_the_full_packet_its_ally_takes_half_of(tmp_path):
    """The Bible line is headed "Allies" (18_disease.md, Court of the Crawling Fever), so the maker itself has no
    Resistance from its own Court while its ally beside it does -- asserted on Hit Points, not on rows."""
    combat, mid, engine = _fight_with_court(tmp_path)
    sow = _own_action(engine, FOE, SOW)
    # the ally first: the maker's own hit may cost it its Concentration, and with it the aura
    for victim, lost in ((ALLY, 7), (WARDEN, 14)):
        before = engine.state.actors[victim].current_hp
        engine._commit_damage(engine.state.actors[victim], 14, "NECROTIC", sow, FOE, None, reaction_depth=0)
        assert before - engine.state.actors[victim].current_hp == lost, (victim, before, engine.state.actors[victim].current_hp)


def test_the_court_live_zone_row_carries_its_card_fields(tmp_path):
    """The Court's live area row in ``table.state(mid)["presentation"]["zones"]`` carries its record card's header
    fields through ``gate5_service._zone_row`` and ``status_text.describe(..., kind="zone")`` without any status key."""
    combat, mid, engine = _fight_with_court(tmp_path)
    table = TabletopService(combat, tmp_path)
    zone_id = _court_zone(engine).zone_id
    row = next(
        (z for z in table.state(mid)["presentation"]["zones"] if z.get("zone_id") == zone_id),
        None,
    )
    assert row is not None, f"Court zone {zone_id} missing from presentation['zones']"
    lines = row["detail"].splitlines()
    for expected in (
        "Requires: CL 10+ (Cultivation Level)",
        "Action: Action",
        "Area: 30-ft aura",
        "Duration: Concentration, up to 1 minute",
    ):
        assert expected in lines, row["detail"]
    assert any(line.startswith("Cost: 7 ") for line in lines), row["detail"]


# -------------------------------------------------------------------------------------------------------- finding 3: Spreading Infection's choice
def _sow(combat, table, mid, state, *, on=None):
    """The Warden's own Sow the Fever Seed, taken from the engine's own legal candidates (the table's attack list
    is the action menu, not the attacks) and committed through ``TabletopService.act``."""
    engine = _engine(combat, mid)
    target = on or FOE
    strike = next(c for c in engine.legal_candidates()
                  if c.source_definition_id.endswith(SOW) and c.actor_id == WARDEN and target in c.target_ids)
    _step(table, mid, state, strike.candidate_id, lambda prompt: None)
    return engine, strike


def _spreading_fight(tmp_path):
    """The Warden Sows the Fever Seed at the Foe, which stands beside one ally and one enemy."""
    combat, table, mid = _start(tmp_path, _roster(spreading=True), positions=NEARBY)
    _sow(combat, table, mid, _turn_of(table, mid, WARDEN), on=FOE)
    engine = _engine(combat, mid)
    bearer = engine.state.actors[FOE]
    assert disease.tokens(engine, engine.state.actors[WARDEN], bearer) >= 1, "the Foe bears no Contagion Token"
    # the bearer stands beside one ally (Fever Ally) and one enemy (Wasting Hand), both inside 10 feet
    assert engine.grid.distance_ft(bearer.position, engine.state.actors[ALLY].position) <= 10
    assert engine.grid.distance_ft(bearer.position, engine.state.actors[MARK].position) <= 10
    return combat, table, mid


def _spreading_prompt(table, mid, choose, limit=14):
    """End turns until the Foe's turn start raises Spreading Infection's question, and answer it with ``choose``."""
    def answer(prompt):
        return choose(prompt) if prompt["context"]["reaction_source_id"] == SPREADING_CHOICE else None

    for _ in range(limit):
        prompts = _end_turn(table, mid, table.state(mid), answer)
        asked = [p for p in prompts if p["context"]["reaction_source_id"] == SPREADING_CHOICE]
        if asked:
            return asked
    raise AssertionError("Spreading Infection never asked")


def test_spreading_infection_really_asks_whether_your_allies_may_be_affected_and_spends_its_price(tmp_path):
    """"You choose whether this talent can affect your allies": the bearer is offered the ally as well as the
    enemy, the labels say which is which and what the choice costs, and answering spends the Reaction and 2 CP."""
    combat, table, mid = _spreading_fight(tmp_path)
    from combat.ext.rider_support import cp_pool

    engine = _engine(combat, mid)
    pool = cp_pool(engine.state.actors[WARDEN])
    before = engine.state.actors[WARDEN].resources[pool]
    assert engine.state.actors[WARDEN].reaction_available is True
    asked = _spreading_prompt(table, mid, lambda prompt: [o for o in _options(prompt) if o == ALLY])
    labels = _labels(asked[0])
    assert sum("an ally" in text for text in labels) >= 1, labels
    assert sum("an enemy" in text for text in labels) >= 1, labels
    assert any("Reaction" in text and "2 CP" in text for text in labels), labels
    assert _options(asked[0]) and ALLY in _options(asked[0]), _options(asked[0])
    assert asked[0]["context"]["reactor_id"] == WARDEN, asked[0]["context"]
    engine = _engine(combat, mid)
    warden = engine.state.actors[WARDEN]
    assert warden.reaction_available is False, "the printed Reaction was not spent"
    assert warden.resources[pool] == before - 2, warden.resources[pool]  # the printed 2 CP
    assert _session(combat, mid).verify()["status"] == "PASS"


def test_the_warden_passing_spreading_infection_keeps_its_reaction_and_its_cp(tmp_path):
    """Passing the printed choice costs nothing."""
    combat, table, mid = _spreading_fight(tmp_path)
    from combat.ext.rider_support import cp_pool

    engine = _engine(combat, mid)
    pool = cp_pool(engine.state.actors[WARDEN])
    before = engine.state.actors[WARDEN].resources[pool]
    asked = _spreading_prompt(table, mid, lambda prompt: None)
    assert _options(asked[0]), asked[0]["choice"]
    engine = _engine(combat, mid)
    warden = engine.state.actors[WARDEN]
    assert warden.reaction_available is True, "a passed choice still spent the Reaction"
    assert warden.resources[pool] == before, warden.resources[pool]
