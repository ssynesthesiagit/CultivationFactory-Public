"""DMGMOD1: typed damage rows split by printed meaning run in fights.

The catch-all ``damage_modifier`` kind carried opposite meanings (add damage
here, reduce it there) with no field telling them apart, so the engine could
only log it. The reviewed rows now type their meaning: a REDUCE row is
``damage_reduction`` and an ADD row is ``extra_damage``. These two fights use
rows read from that typed data (no stand-in effects):

- Iron Forearm Guard (``damage_reduction``: PB + Iron Fist key modifier)
  reduces the damage the owner actually takes by that printed amount.
- Ignite's "Increase Burn Damage" option (``extra_damage``: key ability
  modifier) adds that much damage when the attack hits.

The owner's fixture sheet scores every ability 14 (modifier +2) at CL 15
(Proficiency Bonus 4), which is what its compiled rows carry.
"""
import json

from combat.factory_compiler import TYPED_AUTHORITY
from tests.h1_support import sheet
from tests.worker2_support import FOE, OWNER, candidate, fixture, reload, settle, turn

PB = 4
KEY_MOD = 2


def _committed(engine, target, *, damage_type=None):
    """The damage events committed against one creature (test_a2_r11_foundations' read)."""
    return [e for e in engine.events if e.event_type == 'DAMAGE_COMMITTED'
            and e.target_ids == (target,)
            and (damage_type is None or e.payload.get('damage_type') == damage_type)]


def test_iron_forearm_guard_damage_reduction_row_reduces_the_damage_taken(tmp_path):
    """Iron Forearm Guard: when a melee attack hits, reduce its damage by
    Proficiency Bonus + Iron Fist ability modifier (the two typed
    ``damage_reduction`` rows), so the committed HP loss is the rolled
    damage minus PB 4 and key modifier 2."""
    # The foe hits with a big Unarmed Strike (1 + Strength 10), so the reduction
    # never clamps the damage to 0 and a missed reaction shows as the full amount.
    combat, table, mid = fixture(
        tmp_path, ["TAL_IRON_FIST_IRON_FOREARM_GUARD"],
        ally_position={'x': 2, 'y': 6}, foe_position={'x': 4, 'y': 6}, seed="DMGMOD1RED",
        owner_ac=1, foe_sheet=sheet([], cl=15, score=30))
    engine0 = reload(tmp_path, mid)
    guard = next(row for row in engine0.typed_reaction_rows[OWNER]
                 if row["feature_id"] == "TAL_IRON_FIST_IRON_FOREARM_GUARD")
    assert [e["type"] for e in guard["effects"]][:2] == ["damage_reduction", "damage_reduction"]
    for _attempt in range(6):
        turn(table, mid, FOE)
        settle(table, mid, candidate(combat, mid, 'Unarmed Strike', target=OWNER).candidate_id,
               picks={'reaction:typed.TAL_IRON_FIST_IRON_FOREARM_GUARD': 'first'})
        hits = _committed(reload(tmp_path, mid), OWNER)
        if hits:
            break
        turn(table, mid, OWNER)
    assert hits, "the foe's strike never landed on the owner"
    last = hits[-1]
    rolled = last.payload['rolled_or_pending_damage']
    assert rolled > PB + KEY_MOD, [e.payload for e in hits]
    assert last.payload['hp_damage'] == rolled - PB - KEY_MOD, [e.payload for e in hits]


def test_bell_tower_body_compiles_one_gated_reduction(tmp_path):
    """Bell-Tower Body: the printed "reduce ... by your Proficiency Bonus"
    compiles to ONE reduction row, not a Resistance halving plus a PB
    subtraction, and the "while holding Martial Focus" gate rides the row."""
    combat, table, mid = fixture(tmp_path, ["TAL_IRON_FIST_BELL_TOWER_BODY"])
    engine = reload(tmp_path, mid)
    bps = {"BLUDGEONING", "PIERCING", "SLASHING"}
    covering = [row for row in engine.typed_passive_rows[OWNER]
                if bps & {str(kind).upper() for kind in row.get("damage_types") or ()}]
    defensive = [row for row in covering if row.get("kind") in ("resistance", "reduction")]
    assert [row["kind"] for row in defensive] == ["reduction"], covering
    assert defensive[0]["martial_focus"] is True, defensive
    # The record no longer carries the duplicate Resistance row, and Iron Shirt
    # Practice's one chosen type stays with its feature block, not a second row.
    mechanics = json.loads(TYPED_AUTHORITY.read_text())["mechanics"]
    assert [e["type"] for e in mechanics["TAL_IRON_FIST_BELL_TOWER_BODY"]["effects"]
            if e.get("type") == "resistance"] == []
    assert [e["type"] for e in mechanics["TAL_IRON_FIST_IRON_SHIRT_PRACTICE"]["effects"]] == ["damage_modifier"]


def test_ignite_increase_burn_damage_extra_damage_row_adds_damage(tmp_path):
    """Ignite (Increase Burn Damage): on a hit, the typed ``extra_damage``
    row adds the Path key ability modifier (+2) as its own damage packet,
    on top of the attack's Fire damage."""
    foe_sheet = sheet([], cl=15)
    foe_sheet['ability_scores_and_statistics']['armor_class']['base_value'] = 1
    combat, table, mid = fixture(
        tmp_path, ["FIRE_BASE_IGNITE"], foe_sheet=foe_sheet,
        ally_position={'x': 2, 'y': 6}, foe_position={'x': 5, 'y': 6}, seed="DMGMOD1ADD")
    ask = candidate(combat, mid, 'Ignite: Increase Burn Damage', target=FOE)
    typed = combat._load_session(mid).engine.action_catalog[ask.source_definition_id].parameters['typed']
    extra = next(hit for attack in typed['effects'] for hit in attack.get('on_hit', [])
                 if hit['type'] == 'extra_damage')
    assert extra['formula'] == 'key_ability_modifier'
    hits = []
    for _attempt in range(6):
        settle(table, mid, candidate(combat, mid, 'Ignite: Increase Burn Damage', target=FOE).candidate_id)
        engine = reload(tmp_path, mid)
        hits = _committed(engine, FOE)
        if hits:
            break
        turn(table, mid, FOE)
        turn(table, mid, OWNER)
    assert hits, "Ignite never hit the foe"
    # The base Fire packet rolls dice + key modifier; the printed bonus is its
    # own untyped packet of exactly the key modifier.
    assert any(e.payload['damage_type'] == 'UNTYPED' and e.payload['hp_damage'] == KEY_MOD
               for e in hits), [e.payload for e in hits]
