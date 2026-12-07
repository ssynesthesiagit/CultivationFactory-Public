"""Daemonic Augment: payment alternatives, named pools, the state-carrying options, and one turn gate.

The state-carrying options are unit-tested on their hooks with synthetic fakes, so each claim is checked alone:
the +5 ft extension, the Resistance type prompt (never in preview, never a second bypass), and the mark's
Essence (on first damage, never at mark time). The compiled record is checked from the authority file.
"""

import json
from types import SimpleNamespace

import pytest

from combat import factory_compiler, pending_damage, typed_executor
from combat.ext import daemonic_augment as aug
from combat.ext import needle

AUGMENT = "TAL_DAEMONIC_CULTIVATION_DAEMONIC_AUGMENT"
ESSENCE = "resource:named.devoured_essence"
ESSENCE_NAME = "Devoured Essence"
FOUNDATION = [{"name": ESSENCE_NAME, "resource_id": ESSENCE}]
OPTIONS = ("Bonus Damage", "Concentration Disadvantage", "Increase Movement",
           "Deny Reactions", "Ignore Resistance", "Mark Creature")


class Actor:
    def __init__(self, entity_id, **resources):
        self.entity_id = entity_id
        self.active = True
        self.display_name = entity_id
        self.turn_flags = {}
        self.resources = dict(resources)
        self.resource_maximums = {}
        self.conditions = {}
        self.modifiers = {}
        self.damage_resistances = ()
        self.hit_points = 20
        self.concentration = None
        self.turns_started = 1
        self.passive_ids = ()
        self.augment_ids = ()
        self.action_ids = ()
        self.reaction_ids = ()
        from combat.gate2_runtime_models import Position
        self.position = Position(x=0, y=0)


class Engine:
    def __init__(self, *actors):
        self.state = SimpleNamespace(actors={a.entity_id: a for a in actors}, round_number=1,
                                     current_actor_id=actors[0].entity_id, zones={}, terminal_result=None)
        self.typed_passive_rows = {}
        self.typed_reaction_rows = {}
        self.action_catalog = {}
        self.events = []
        self.gains = []

    def damage_context(self):
        return getattr(self, "_damage_packet_context", None)

    def _on_battlefield(self, actor):
        return actor.active

    def _append_event(self, event_type, source, **kwargs):
        self.events.append((event_type, source, kwargs))

    def _gain_resource(self, actor, resource, amount, source):
        self.gains.append((actor.entity_id, resource, amount, source))
        actor.resources[resource] = actor.resources.get(resource, 0) + amount

    def _apply_condition(self, target, condition, source, owner, expires_on=None):
        target.conditions[condition] = SimpleNamespace(condition_id=condition, owner=owner)

    def _remove_condition(self, target, condition, source):
        target.conditions.pop(condition, None)


def _marker(kind, **extra):
    return {"type": kind, "modifier_once": AUGMENT, "modifier_once_period": "turn", **extra}


def _with_essence(actor):
    """The owner's Devoured Essence pool, as the sphere grants it (a named pool with its own maximum)."""
    actor.resources[ESSENCE] = 0
    actor.resource_maximums[ESSENCE] = 10
    return actor


def _record():
    with open(factory_compiler.TYPED_AUTHORITY, encoding="utf-8") as handle:
        return json.load(handle)["mechanics"][AUGMENT]


# --- payment alternatives: the printed three-way cost reaches modifier.cost ---------------------------

def test_the_printed_three_way_cost_is_three_alternatives_in_the_record():
    cost = _record()["modifier"]["cost"]
    assert [[(part["resource"], part["amount"]) for part in way] for way in cost] == [
        [("cp", 1)], [("stamina", 1)], [("devoured_essence", 1)]]


def test_an_owned_named_pool_resolves_to_its_resource_id():
    modifier = {"cost": [[{"resource": "devoured_essence", "amount": 1}]]}
    assert factory_compiler._modifier_payments(modifier, [], "qi", [], FOUNDATION) == [
        (0, [(ESSENCE, 1)], "1 Devoured Essence")]


def test_an_unowned_named_pool_is_not_offered():
    modifier = {"cost": [[{"resource": "devoured_essence", "amount": 1}]]}
    assert factory_compiler._modifier_payments(modifier, [], "qi", [], []) == []


def test_an_unowned_pool_drops_only_its_own_way():
    modifier = {"cost": [[{"resource": "cp", "amount": 1}], [{"resource": "devoured_essence", "amount": 1}]]}
    assert [n for n, _c, _w in factory_compiler._modifier_payments(modifier, [], "qi", [], [])] == [0]
    assert [n for n, _c, _w in factory_compiler._modifier_payments(modifier, [], "qi", [], FOUNDATION)] == [0, 1]


# --- the six options and the stray top-level rows -----------------------------------------------------

def test_the_talent_has_no_top_level_effect_of_its_own():
    assert _record()["effects"] == []


def test_all_six_options_are_one_once_per_turn_modifier():
    record = _record()["modifier"]
    assert [option["label"] for option in record["options"]] == list(OPTIONS)
    assert record["limit"] == "once_per_turn"
    deny = next(option for option in record["options"] if option["label"] == "Deny Reactions")
    assert deny["effects"] == []  # offered but resolved manually under its printed gate


# --- G1: the Augment reaches any sphere technique, not only attacks -----------------------------------

def test_the_augment_reaches_any_sphere_technique():
    record = _record()["modifier"]
    assert record["scope"] == "any_sphere_technique"
    assert record.get("any_sphere") is True


# --- G4: the Augment is offered on weapon attacks and Unarmed Strikes too, not only sphere techniques -----

def test_the_augment_scope_is_composable_kinds_for_attacks_and_sphere_techniques():
    record = _record()["modifier"]
    assert set(record["scope_kinds"]) == {"any_sphere_technique", "any_attack"}
    # A broad paid modifier must not be truncated to the three strongest families.
    assert record["all_targets"] is True


def _bundle(actor_id="actor:factory.augment", extra_talents=()):
    spheres = ["tianxia.sphere.daemonic_cultivation", "tianxia.sphere.lightning"]
    with open(factory_compiler.TYPED_AUTHORITY, encoding="utf-8") as handle:
        mechanics = json.load(handle)["mechanics"]
    bases = [key for key, row in mechanics.items()
             if row.get("sphere_id") in spheres and row.get("kind") == "base_ability"]
    sheet = {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Body Refining", "key_ability": "STR"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": ability, "score": 16, "modifier": 3}
                          for ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Stamina", "maximum": 60},
            "armor_class": {"base_value": 14}, "hit_points": {"maximum": 80},
            "speed": {"walking_ft": 30}, "technique_save_dc": 16, "technique_attack_bonus": 8,
        },
        "path_and_subpath": {"path_record_ids": ["tianxia.path.body_refining"]},
        "equipment": [{"starting_kit": {"items": [
            {"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}],
        "spheres_and_talents": {"sphere_record_ids": spheres, "learned_talent_record_ids": [AUGMENT, *extra_talents],
                                "automatic_sphere_component_record_ids": bases},
    }
    return factory_compiler.compile_character(sheet, actor_id=actor_id)


def _compiled_augment_hosts():
    bundle = _bundle(extra_talents=("TAL_LIGHTNING_CHAIN_BOLT",))
    names = [row["display_name"] for row in bundle["action_catalog"]]
    return {name.split(" + Daemonic Augment")[0] for name in names if " + Daemonic Augment" in name}


def test_the_augment_is_offered_on_a_weapon_attack_unarmed_strike_and_another_sphere_technique():
    hosts = _compiled_augment_hosts()
    assert "Fu (Short Axe) attack" in hosts     # a weapon attack
    assert "Unarmed Strike" in hosts            # an Unarmed Strike
    assert "Lightning Lash: Charge" in hosts    # a sphere technique from another sphere
    assert "Chain Bolt" in hosts               # a fourth family must not be capped away


# --- G3: Deny Reactions is manual, never an automated option ------------------------------------------

def test_deny_reactions_remains_offered_but_manual():
    option = next(option for option in _record()["modifier"]["options"] if option["label"] == "Deny Reactions")
    assert option["effects"] == []


def test_concentration_mode_is_bound_to_the_causing_damage_packet(monkeypatch):
    from combat import concentration
    actor, foe = Actor("actor"), Actor("foe")
    engine = Engine(actor, foe)
    marker = {"type": "daemonic_augment_concentration_disadvantage"}
    action = SimpleNamespace(parameters={"typed": {"effects": [marker]}})
    engine.action_catalog = {"action:trigger": action}
    packet = SimpleNamespace(target_id=foe.entity_id, source_id="action:trigger", source_actor_id=actor.entity_id,
                             transaction_id="transaction:trigger")
    monkeypatch.setattr(pending_damage, "current", lambda _engine: packet)
    assert concentration.save_contributions(engine, foe, resolve_bonus=False)[0] == {"DISADVANTAGE"}
    # The selected mode is consumed by this activation, not left for a later packet/save.
    assert concentration.save_contributions(engine, foe, resolve_bonus=False)[0] == set()
    # Deferred saves have neither a transaction nor an event_sequence on the packet.
    engine.state.event_sequence = 12
    packet.transaction_id = None
    assert concentration.save_contributions(engine, foe, resolve_bonus=False)[0] == {"DISADVANTAGE"}
    assert concentration.save_contributions(engine, foe, resolve_bonus=False)[0] == set()
    engine.state.event_sequence += 1
    assert concentration.save_contributions(engine, foe, resolve_bonus=False)[0] == {"DISADVANTAGE"}


def test_unrelated_damage_does_not_receive_augment_concentration_disadvantage(monkeypatch):
    from combat import concentration
    actor, foe = Actor("actor"), Actor("foe")
    engine = Engine(actor, foe)
    engine.action_catalog = {"action:other": SimpleNamespace(parameters={"typed": {"effects": []}})}
    packet = SimpleNamespace(target_id=foe.entity_id, source_id="action:other", source_actor_id=actor.entity_id,
                             transaction_id="transaction:other")
    monkeypatch.setattr(pending_damage, "current", lambda _engine: packet)
    assert concentration.save_contributions(engine, foe, resolve_bonus=False)[0] == set()


def test_augment_disadvantage_applies_to_its_concentration_save_not_a_later_hit():
    from pathlib import Path
    from combat import typed_executor
    from combat.gate2_runtime_models import ActionIntent
    from combat.gate4_engine import Gate4ControllerEngine

    actor_id = "actor:factory.augment"
    engine = Gate4ControllerEngine(Path(__file__).resolve().parents[1], match_seed="AUGMENT-CONCENTRATION",
                                   typed_bundles=(_bundle(actor_id), _bundle("actor:factory.an")),
                                   roster_setup={"primary_actor_ids": [actor_id, "actor:factory.an"] ,
                                                 "team_by_actor": {actor_id: "team:a", "actor:factory.an": "team:b"}})
    actor, target = engine.state.actors[actor_id], engine.state.actors["actor:factory.an"]
    target.armor_class = 0
    engine._start_concentration(target, "test:held-concentration")
    chosen = next(row for row in engine.action_catalog.values()
                  if row.owner_id == actor_id and row.display_name.startswith("Unarmed Strike + Daemonic Augment")
                  and "Concentration Disadvantage" in row.display_name)
    chosen = chosen.model_copy(deep=True)
    chosen.parameters["typed"]["numbers"]["attack_bonus"] = 100
    engine.action_catalog[chosen.source_definition_id] = chosen
    target_id = target.entity_id

    def strike(action):
        intent = ActionIntent(intent_id=f"test:{action.source_definition_id}", decision_id="test:decision",
                              candidate_id="test:candidate", state_version=engine.state.state_version,
                              actor_id=actor_id, target_ids=(target_id,))
        candidate = SimpleNamespace(target_ids=(target_id,), destination=None, option_ids=())
        engine._active_intent = intent
        typed_executor.resolve_typed(engine, actor, target, action, candidate, intent)

    strike(chosen)
    saves = [roll for roll in engine.rolls if "CONCENTRATION" in str(roll.reason).upper()]
    assert saves and saves[-1].mode == "DISADVANTAGE"

    ordinary = next(row for row in engine.action_catalog.values()
                    if row.owner_id == actor_id and row.display_name == "Unarmed Strike")
    ordinary = ordinary.model_copy(deep=True)
    ordinary.parameters["typed"]["numbers"]["attack_bonus"] = 100
    engine.action_catalog[ordinary.source_definition_id] = ordinary
    strike(ordinary)
    saves = [roll for roll in engine.rolls if "CONCENTRATION" in str(roll.reason).upper()]
    assert len(saves) >= 2 and saves[-1].mode == "NORMAL"


# --- G2: weapon damage is a printed Ignore Resistance target ------------------------------------------

def test_ignore_resistance_names_weapon_damage_in_the_record():
    option = next(o for o in _record()["modifier"]["options"] if o["label"] == "Ignore Resistance")
    assert "weapon" in option["effects"][0]["damage_types"]


def _weapon_typed(damage_type="SLASHING"):
    return {"effects": [_marker("daemonic_augment_resistance"),
                        {"type": "attack", "attack_kind": "weapon",
                         "on_hit": [{"type": "damage", "weapon_damage": True}]}],
            "weapon": {"damage_type": damage_type}}


def test_a_physical_weapon_packet_maps_to_the_weapon_option():
    assert aug._damage_types(_weapon_typed("SLASHING")) == ("SLASHING",)
    assert aug._damage_types(_weapon_typed("BLUDGEONING")) == ("BLUDGEONING",)
    assert aug._damage_types(_weapon_typed("FIRE")) == ("FIRE",)
    assert aug._damage_types(_weapon_typed("LIGHTNING")) == ()


def test_weapon_resistance_is_asked_and_ignored_for_a_physical_packet(monkeypatch):
    target, actor = Actor("foe"), Actor("actor")
    target.modifiers["r"] = SimpleNamespace(target_field="damage_resistance", value="SLASHING")
    engine = Engine(actor, target)
    asked = []
    monkeypatch.setattr(pending_damage, "current", lambda _engine: SimpleNamespace(transaction_id=2, source_actor_id=actor.entity_id))
    monkeypatch.setattr(needle, "ask", lambda *a, **k: asked.append(a[5]) or ["SLASHING"])
    assert aug._ignore_resistance(engine, "SLASHING", _weapon_typed("SLASHING"), actor.entity_id, target, ordinary=True) is True
    assert asked == [["SLASHING"]]
    assert aug._ignore_resistance(engine, "BLUDGEONING", _weapon_typed("SLASHING"), actor.entity_id, target, ordinary=True) is None
    assert asked == [["SLASHING"]]  # no bypass for a different physical type


# --- G5: Resistance never pierces Immunity ------------------------------------------------------------

def test_ignore_resistance_never_pierces_immunity(monkeypatch):
    # Engine-level (the first version called the hook with ordinary unset, so it passed without the fix): an immune target
    # with ordinary Resistance to the same type. _defenses must not hand the hook an ordinary decision, so nothing is asked,
    # claimed or spent. Fails without ordinary=ordinary and not immune in typed_reactions._defenses.
    from pathlib import Path
    from combat import typed_reactions
    from combat.gate2_runtime_content import AN
    from combat.gate4_engine import Gate4ControllerEngine

    actor_id = "actor:factory.augment"
    engine = Gate4ControllerEngine(Path(__file__).resolve().parents[1], match_seed="AUGMENT-IMMUNE",
                                   typed_bundles=(_bundle(),),
                                   roster_setup={"primary_actor_ids": [actor_id, AN],
                                                 "team_by_actor": {actor_id: "team:a", AN: "team:b"},
                                                 "starting_positions": {actor_id: {"x": 3, "y": 6}, AN: {"x": 4, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    engine.state.current_actor_id = actor_id
    engine._system_start_turn()
    actor, target = engine.state.actors[actor_id], engine.state.actors[AN]
    engine._add_modifier(target, "test:resist", "damage_resistance", "ADD", "POISON", "SELF", expires_on="UNTIL_REMOVED")
    engine._add_modifier(target, "test:immune", "damage_immunity", "ADD", "POISON", "SELF", expires_on="UNTIL_REMOVED")
    monkeypatch.setattr(needle, "ask", lambda *a, **k: pytest.fail("asked to pierce Immunity"))
    with pending_damage.scope(engine, target, 10, "POISON", "test:augment", actor.entity_id):
        result = typed_reactions._defenses(engine, target, "POISON", "test:augment", actor.entity_id,
                                           typed_profile=_resist_typed())
    assert result["immune"] and not result["resistance_suppressed"]
    assert "_daemonic_augment_claims" not in engine.__dict__
    assert not aug._spent(engine, actor, _marker("daemonic_augment_resistance"))


# --- once-per-turn across options ---------------------------------------------------------------------

def test_any_option_closes_the_gate_for_every_other_option():
    actor = Actor("actor")
    engine = Engine(actor)
    movement, resistance, mark = (_marker("forced_movement_bonus"), _marker("daemonic_augment_resistance"),
                                  _marker("daemonic_augment_mark"))
    assert not aug._spent(engine, actor, resistance)
    aug._spend(engine, actor, movement)
    assert aug._spent(engine, actor, resistance) and aug._spent(engine, actor, mark)


# --- Increase Movement: +5 ft extends the trigger, once -----------------------------------------------

def test_increase_movement_extends_the_triggering_push_once_per_turn():
    actor, foe, other = Actor("actor"), Actor("foe"), Actor("other")
    engine = Engine(actor, foe, other)
    marker = _marker("forced_movement_bonus", distance_ft=5)
    typed = {"effects": [marker]}
    ctx = SimpleNamespace(engine=engine, actor=actor, typed=typed, damage_cache={})
    row = {"type": "forced_movement"}
    assert aug._movement_bonus(ctx, foe, row) == 5
    assert aug._movement_bonus(ctx, other, row) == 5
    from combat.effect_eligibility import modifier_key
    assert actor.turn_flags == {modifier_key(marker): True}
    assert aug._movement_bonus(ctx, foe, {"type": "forced_movement"}) is None
    later = SimpleNamespace(engine=engine, actor=actor, typed=typed, damage_cache={})
    assert aug._movement_bonus(later, foe, row) is None
    assert aug._movement_bonus(later, other, row) is None


# --- Ignore Resistance: asked at the packet, ordinary Resistance only, never in preview ----------------

def _resist_typed():
    return {"effects": [_marker("daemonic_augment_resistance"), {"type": "damage", "damage_types": ["poison"]}]}


def test_resistance_is_never_asked_in_preview(monkeypatch):
    target, actor = Actor("foe"), Actor("actor")
    target.modifiers["r"] = SimpleNamespace(target_field="damage_resistance", value="POISON")
    engine = Engine(actor, target)
    monkeypatch.setattr(pending_damage, "current", lambda _engine: None)
    monkeypatch.setattr(needle, "ask", lambda *a, **k: pytest.fail("asked in preview"))
    assert aug._ignore_resistance(engine, "POISON", _resist_typed(), actor.entity_id, target) is None


def test_resistance_asks_the_type_at_the_packet_and_pierces_ordinary_resistance_once(monkeypatch):
    target, actor = Actor("foe"), Actor("actor")
    target.modifiers["r"] = SimpleNamespace(target_field="damage_resistance", value="POISON")
    engine = Engine(actor, target)
    asked = []
    monkeypatch.setattr(pending_damage, "current", lambda _engine: SimpleNamespace(transaction_id=1, source_actor_id=actor.entity_id))
    monkeypatch.setattr(needle, "ask", lambda *a, **k: asked.append(a[5]) or ["POISON"])
    assert aug._ignore_resistance(engine, "POISON", _resist_typed(), actor.entity_id, target, ordinary=True) is True
    assert asked == [["POISON"]]
    # Recreated intent objects with the same stable id share the decision, but a new activation asks again.
    engine._active_intent = SimpleNamespace(intent_id="first")
    assert aug._choice(engine, pending_damage.current(engine), _resist_typed(), target, "POISON") == "POISON"
    engine._active_intent = SimpleNamespace(intent_id="first")
    assert aug._choice(engine, pending_damage.current(engine), _resist_typed(), target, "POISON") == "POISON"
    engine._active_intent = SimpleNamespace(intent_id="second")
    assert aug._choice(engine, pending_damage.current(engine), _resist_typed(), target, "POISON") == "POISON"
    assert asked == [["POISON"], ["POISON"], ["POISON"]]


def test_resistance_never_applies_without_ordinary_resistance(monkeypatch):
    target, actor = Actor("foe"), Actor("actor")  # no Resistance: nothing to ignore (Immunity is never reached here)
    engine = Engine(actor, target)
    monkeypatch.setattr(pending_damage, "current", lambda _engine: SimpleNamespace(transaction_id=1, source_actor_id=actor.entity_id))
    monkeypatch.setattr(needle, "ask", lambda *a, **k: pytest.fail("asked with nothing to ignore"))
    assert aug._ignore_resistance(engine, "POISON", _resist_typed(), actor.entity_id, target) is None


# --- Mark Creature: Essence on first damage, not at mark time -----------------------------------------

def _mark_context(engine, actor, *targets):
    return SimpleNamespace(engine=engine, actor=actor, typed={"effects": [_marker("daemonic_augment_mark")]},
                           targets=list(targets), target=targets[0] if len(targets) == 1 else None,
                           action=SimpleNamespace(source_definition_id="action:trigger"))


def _committed_damage(actor, target, *, hp=0, absorbed=0):
    return SimpleNamespace(event_type="DAMAGE_COMMITTED", actor_id=actor.entity_id,
                           source_definition_id="action:trigger", target_ids=(target.entity_id,),
                           payload={"hp_damage": hp, "temporary_hp_absorbed": absorbed})


def test_a_miss_does_not_mark_a_creature():
    actor, foe = Actor("actor"), Actor("foe")
    engine = Engine(actor, foe)
    engine.events.append(SimpleNamespace(event_type="ACTION_DECLARED", actor_id=actor.entity_id,
                                         source_definition_id="action:trigger"))
    aug._mark(_mark_context(engine, actor, foe), {"type": "daemonic_augment_mark"})
    assert not foe.conditions


def test_zero_damage_does_not_mark_a_creature():
    actor, foe = Actor("actor"), Actor("foe")
    engine = Engine(actor, foe)
    engine.events.extend([SimpleNamespace(event_type="ACTION_DECLARED", actor_id=actor.entity_id,
                                          source_definition_id="action:trigger"),
                          _committed_damage(actor, foe)])
    aug._mark(_mark_context(engine, actor, foe), {"type": "daemonic_augment_mark"})
    assert not foe.conditions


def test_mark_selects_a_creature_that_took_damage_instead_of_first_area_target():
    actor, untouched, damaged = Actor("actor"), Actor("untouched"), Actor("damaged")
    engine = Engine(actor, untouched, damaged)
    engine.events.extend([SimpleNamespace(event_type="ACTION_DECLARED", actor_id=actor.entity_id,
                                          source_definition_id="action:trigger"),
                          _committed_damage(actor, damaged, hp=4)])
    aug._mark(_mark_context(engine, actor, untouched, damaged), {"type": "daemonic_augment_mark"})
    assert not untouched.conditions
    assert damaged.conditions


def test_marking_gains_no_essence(monkeypatch):
    actor, foe = Actor("actor"), Actor("foe")
    engine = Engine(actor, foe)
    engine.events.extend([SimpleNamespace(event_type="ACTION_DECLARED", actor_id=actor.entity_id,
                                          source_definition_id="action:trigger"),
                          _committed_damage(actor, foe, absorbed=4)])
    aug._mark(_mark_context(engine, actor, foe), {"type": "daemonic_augment_mark"})
    assert engine.gains == []
    assert foe.conditions


def test_mark_with_no_essence_pool_invents_no_maximum(monkeypatch):
    actor, foe = Actor("actor"), Actor("foe")  # no Devoured Essence pool: nothing printed to gain into
    engine = Engine(actor, foe)
    monkeypatch.setattr(typed_executor, "bears_mark", lambda target, owner, mark=None: True)
    aug._mark_pays_on_damage(SimpleNamespace(engine=engine, actor=actor), foe, 4)
    assert engine.gains == [] and ESSENCE not in actor.resources and actor.resource_maximums == {}


def test_first_damage_to_the_marked_creature_gains_one_essence_once_a_round(monkeypatch):
    actor, foe = _with_essence(Actor("actor")), Actor("foe")
    engine = Engine(actor, foe)
    monkeypatch.setattr(typed_executor, "bears_mark", lambda target, owner, mark=None: True)
    ctx = SimpleNamespace(engine=engine, actor=actor)
    aug._mark_pays_on_damage(ctx, foe, 4)
    aug._mark_pays_on_damage(ctx, foe, 4)
    assert engine.gains == [(actor.entity_id, ESSENCE, 1, AUGMENT)]


# --- Ignore Resistance settles at commit: damage_defended notifies, final_damage spends and logs --------

@pytest.fixture
def resist_packet(monkeypatch):
    from combat import typed_reactions
    target, actor = Actor("foe"), Actor("actor")
    target.modifiers["r"] = SimpleNamespace(target_field="damage_resistance", value="POISON")
    engine = Engine(actor, target)
    typed = _resist_typed()
    monkeypatch.setattr(typed_reactions, "_typed", lambda _engine, _source: typed)
    monkeypatch.setattr(pending_damage, "current", lambda _engine: SimpleNamespace(transaction_id=7, source_actor_id=actor.entity_id))
    monkeypatch.setattr(needle, "ask", lambda *a, **k: ["POISON"])
    assert aug._ignore_resistance(engine, "POISON", typed, actor.entity_id, target, ordinary=True) is True
    return SimpleNamespace(engine=engine, actor=actor, target=target, typed=typed)


def _suppressed_packet(p, source="src"):
    aug._record_resistance(p.engine, p.target, "POISON", source, p.actor.entity_id,
                           {"resist": False, "resistance_suppressed": True})


def test_damage_defended_asks_nothing_and_spends_nothing(resist_packet, monkeypatch):
    monkeypatch.setattr(needle, "ask", lambda *a, **k: pytest.fail("asked in damage_defended"))
    _suppressed_packet(resist_packet)
    assert not resist_packet.actor.turn_flags
    assert resist_packet.engine.events == []


def test_final_damage_spends_the_gate_and_writes_one_fight_log_entry_at_commit(resist_packet):
    p = resist_packet
    _suppressed_packet(p)
    marker = _marker("daemonic_augment_resistance")
    answer = aug._settle_resistance(p.engine, p.target, 5, "POISON", "src", p.actor.entity_id, None)
    assert answer["reduction"] == 0 and callable(answer["settle"])
    assert not aug._spent(p.engine, p.actor, marker)  # nothing is paid before the packet commits
    answer["settle"](0)
    assert aug._spent(p.engine, p.actor, marker)
    assert [event[0] for event in p.engine.events] == ["PASSIVE_TRIGGERED"]
    assert "Poison" in p.engine.events[0][2]["payload"]["trigger"]
    # the once-per-turn gate: a second packet this turn gets no receipt and no second entry
    assert aug._settle_resistance(p.engine, p.target, 5, "POISON", "src", p.actor.entity_id, None) is None


def test_no_receipt_means_no_spend_and_no_entry(resist_packet):
    p = resist_packet
    assert aug._settle_resistance(p.engine, p.target, 5, "POISON", "src", p.actor.entity_id, None) is None
    assert not aug._spent(p.engine, p.actor, _marker("daemonic_augment_resistance"))
    assert p.engine.events == []


def test_a_packet_that_still_has_resistance_records_no_receipt(resist_packet):
    p = resist_packet
    aug._record_resistance(p.engine, p.target, "POISON", "src", p.actor.entity_id,
                           {"resist": True, "resistance_suppressed": True})
    assert aug._settle_resistance(p.engine, p.target, 5, "POISON", "src", p.actor.entity_id, None) is None



def test_a_second_packet_this_turn_is_not_claimed_once_the_gate_is_spent(resist_packet):
    p = resist_packet
    _suppressed_packet(p)
    aug._settle_resistance(p.engine, p.target, 5, "POISON", "src", p.actor.entity_id, None)["settle"](0)
    assert aug._spent(p.engine, p.actor, _marker("daemonic_augment_resistance"))
    assert aug._ignore_resistance(p.engine, "POISON", p.typed, p.actor.entity_id, p.target, ordinary=True) is None


def test_penetration_suppression_is_not_attributed_to_the_augment(resist_packet, monkeypatch):
    p = resist_packet
    monkeypatch.setattr(pending_damage, "current", lambda _engine: SimpleNamespace(transaction_id=8, source_actor_id=p.actor.entity_id))
    # Suppressed by something else (no Augment claim for transaction 8): no receipt, no spend, no entry.
    aug._record_resistance(p.engine, p.target, "POISON", "src", p.actor.entity_id,
                           {"resist": False, "resistance_suppressed": True})
    assert aug._settle_resistance(p.engine, p.target, 5, "POISON", "src", p.actor.entity_id, None) is None
    assert not aug._spent(p.engine, p.actor, _marker("daemonic_augment_resistance"))
    assert p.engine.events == []


def test_the_claim_needs_the_engine_to_have_found_ordinary_resistance(monkeypatch):
    target, actor = Actor("foe"), Actor("actor")  # the engine published no ordinary-Resistance decision
    engine = Engine(actor, target)
    monkeypatch.setattr(pending_damage, "current", lambda _engine: SimpleNamespace(transaction_id=3, source_actor_id=actor.entity_id))
    monkeypatch.setattr(needle, "ask", lambda *a, **k: pytest.fail("asked without ordinary Resistance"))
    assert aug._ignore_resistance(engine, "POISON", _resist_typed(), actor.entity_id, target) is None
    assert not engine.__dict__.get("_daemonic_augment_claims")


# --- Review fix 1: the ordinary-Resistance decision is a hook argument, never an engine flag ---------------

def test_defenses_publishes_no_engine_flag_and_passes_the_decision_to_the_hook(monkeypatch):
    """Fails on the old code: _defenses wrote engine.__dict__["_resistance_ordinary_now"] around the bypass call."""
    from pathlib import Path
    from combat import typed_reactions
    from combat.gate2_runtime_content import AN
    from combat.gate4_engine import Gate4ControllerEngine

    actor_id = "actor:factory.augment"
    engine = Gate4ControllerEngine(Path(__file__).resolve().parents[1], match_seed="AUGMENT-RESIST",
                                   typed_bundles=(_bundle(),),
                                   roster_setup={"primary_actor_ids": [actor_id, AN],
                                                 "team_by_actor": {actor_id: "team:a", AN: "team:b"}})
    actor, target = engine.state.actors[actor_id], engine.state.actors[AN]
    engine._add_modifier(target, "test:resist", "damage_resistance", "SET", "POISON", "SELF",
                         expires_on="UNTIL_REMOVED")
    seen = []

    def choose(eng, *args, **kwargs):
        seen.append("_resistance_ordinary_now" in eng.__dict__)
        return ["POISON"]

    monkeypatch.setattr(needle, "ask", choose)
    with pending_damage.scope(engine, target, 10, "POISON", "test:augment", actor.entity_id):
        result = typed_reactions._defenses(engine, target, "POISON", "test:augment", actor.entity_id,
                                           typed_profile=_resist_typed())
    assert seen == [False]
    assert result["resistance_suppressed"] and not result["resist"]
    assert "_resistance_ordinary_now" not in engine.__dict__


def test_the_bypass_hook_receives_the_ordinary_decision_as_an_argument(monkeypatch):
    from combat import typed_reactions
    from combat import ext as ext_pkg
    target, actor = Actor("foe"), Actor("actor")
    engine = Engine(actor, target)
    calls = []

    def fake_run(name, *args, **kwargs):
        calls.append((name, kwargs))
        return [False]

    monkeypatch.setattr(ext_pkg, "has", lambda name: name == "resistance_ignored")
    monkeypatch.setattr(ext_pkg, "run", fake_run)
    typed_reactions._resistance_ignored(engine, "POISON", _resist_typed(), actor.entity_id, target, ordinary=True)
    assert calls == [("resistance_ignored", {"ordinary": True})]


# --- Restored from main: immunity, weapon share, printed types, executor gate, activation identity ---

def _weapon_packet(engine, actor, target):
    """The packet context gate2_engine commits for a weapon hit, with its real fields."""
    engine._pending_damage_context = SimpleNamespace(
        amount=7, damage_type="SLASHING", pressure_kind="damage", source_id="WEAPON_SOURCE",
        source_actor_id=actor.entity_id, target_id=target.entity_id, hostile=True, source_wounded=False,
        source_flags=frozenset(), event_sequence=0, transaction_id=1, resources_before=(), hp_before=0)


def _weapon_fight(*modifiers):
    target, actor = Actor("foe"), Actor("actor")
    for name, field, value in modifiers:
        target.modifiers[name] = SimpleNamespace(target_field=field, value=value)
    engine = Engine(actor, target)
    engine.action_catalog["WEAPON_SOURCE"] = SimpleNamespace(parameters={"typed": _weapon_typed()})
    _weapon_packet(engine, actor, target)
    return engine, actor, target


def test_immunity_probe_is_read_only_and_switches_off_resistance_bypass(monkeypatch):
    from combat import typed_reactions
    actor, target = Actor("actor"), Actor("foe")
    engine = Engine(actor, target)
    seen = {}

    def fake_defenses(engine, target, damage_type, source_definition_id, source_actor_id, **kwargs):
        seen["bypass_off"] = engine.__dict__.get("_immunity_probe") is True
        return {"immune": True}

    monkeypatch.setattr(typed_reactions, "_defenses", fake_defenses)
    monkeypatch.setattr(typed_reactions, "additional_defenses", lambda *a, **k: [])
    assert typed_reactions.target_immune(engine, target, "POISON", {}, actor.entity_id,
                                         source_definition_id="WEAPON_SOURCE") is True
    assert seen == {"bypass_off": True}
    assert engine.__dict__.get("_immunity_probe") is False  # restored after the probe


def test_an_immune_target_with_ordinary_resistance_is_never_asked_or_spent(monkeypatch):
    # Ignore Resistance pierces ordinary Resistance only (rules text: "never pierces Immunity"). The target has both.
    from combat import typed_reactions
    target, actor = Actor("foe"), Actor("actor")
    target.modifiers["r"] = SimpleNamespace(target_field="damage_resistance", value="POISON")
    target.modifiers["i"] = SimpleNamespace(target_field="damage_immunity", value="POISON")
    engine = Engine(actor, target)
    marker = _marker("daemonic_augment_resistance")
    monkeypatch.setattr(pending_damage, "current", lambda _engine: SimpleNamespace(
        transaction_id=1, source_actor_id=actor.entity_id, source_id="WEAPON_SOURCE"))
    monkeypatch.setattr(needle, "ask", lambda *a, **k: pytest.fail("asked for an Immune target"))
    assert aug._ignore_resistance(engine, "POISON", _resist_typed(), actor.entity_id, target) is None
    aug._settle_resistance(engine, target, 0, "POISON", "WEAPON_SOURCE", actor.entity_id, None)
    assert not actor.turn_flags  # no spend
    assert not [e for e in engine.events if e[0] == "PASSIVE_TRIGGERED" and e[1] == AUGMENT]  # no Augment trigger
    assert not aug._spent(engine, actor, marker)  # the gate stays open for the other options


def test_the_printed_weapon_damage_share_ignores_ordinary_physical_resistance(monkeypatch):
    # The printed list ends "... Force, or weapon damage": a weapon packet names Slashing (never "weapon"), so the
    # share has to resolve on that physical type or the option is paid for and halves nothing.
    from combat import typed_reactions
    engine, actor, target = _weapon_fight(("r", "damage_resistance", "SLASHING"))
    asked = []
    monkeypatch.setattr(needle, "ask", lambda *a, **k: asked.append(a[5]) or [a[5][0]])
    assert typed_reactions.damage_factor(engine, target, "SLASHING", "WEAPON_SOURCE", actor.entity_id) == 1.0
    assert asked == [["SLASHING"]]  # the weapon's own physical type, the printed share


def test_the_weapon_damage_share_never_pierces_immunity(monkeypatch):
    from combat import typed_reactions
    engine, actor, target = _weapon_fight(("r", "damage_resistance", "SLASHING"),
                                          ("i", "damage_immunity", "SLASHING"))
    monkeypatch.setattr(needle, "ask", lambda *a, **k: pytest.fail("asked for an Immune target"))
    assert typed_reactions.damage_factor(engine, target, "SLASHING", "WEAPON_SOURCE", actor.entity_id) == 0.0


def test_only_the_printed_damage_types_are_offered():
    # A trigger that deals a type outside the printed list (Lightning) is offered only its printed types.
    typed = {"effects": [_marker("daemonic_augment_resistance"),
                         {"type": "damage", "damage_types": ["lightning", "fire"]}]}
    assert aug._damage_types(typed) == ("FIRE",)


def test_the_executor_runs_a_zero_damage_mark_without_closing_the_augment():
    # The executor must not spend the once-per-turn gate for a Mark that places nothing (no damage landed).
    from combat.typed_executor import Context, run_effects
    actor, foe = Actor("actor"), Actor("foe")
    engine = Engine(actor, foe)
    row = _marker("daemonic_augment_mark")
    action = SimpleNamespace(action_id="daemonic_augment", name="Daemonic Augment", owner_id=actor.entity_id,
                             source_definition_id="WEAPON_SOURCE", parameters={"typed": {"effects": [row]}})
    run_effects(Context(engine, actor, action, None, {"effects": [row]}, [foe], foe, {}), [row])
    assert foe.conditions == {} and not actor.turn_flags
    assert not aug._spent(engine, actor, row)


def test_a_later_activation_is_asked_again_even_if_a_freed_intent_id_is_reused(monkeypatch):
    # Two activations, two intent objects. Simulate CPython reusing the first intent's id() for the second: the answer
    # is keyed on the intent object itself, so the second activation still asks and applies its own type.
    target, actor = Actor("foe"), Actor("actor")
    target.modifiers["r"] = SimpleNamespace(target_field="damage_resistance", value="POISON")
    target.modifiers["a"] = SimpleNamespace(target_field="damage_resistance", value="ACID")
    engine = Engine(actor, target)
    typed = {"effects": [_marker("daemonic_augment_resistance"),
                         {"type": "damage", "damage_types": ["poison", "acid"]}]}
    pending = SimpleNamespace(transaction_id=1, source_actor_id=actor.entity_id, source_id="WEAPON_SOURCE")
    answers, asked = iter([["POISON"], ["ACID"]]), []
    monkeypatch.setattr(needle, "ask", lambda *a, **k: asked.append(a[5]) or next(answers))
    monkeypatch.setattr(aug, "id", lambda _obj: 42, raising=False)  # every intent looks like the same id()
    engine._active_intent = SimpleNamespace(intent_id=1)
    assert aug._choice(engine, pending, typed, target, "POISON") == "POISON"
    engine._active_intent = SimpleNamespace(intent_id=2)  # a second activation: must ask again, not reuse "POISON"
    assert aug._choice(engine, pending, typed, target, "ACID") == "ACID"
    assert len(asked) == 2
    assert aug._choice(engine, pending, typed, target, "ACID") == "ACID"  # same activation: no new question
    assert len(asked) == 2
