"""Source-backed Ninpo imports -> native table intents -> cold reload/replay.

No runtime conditions, successful receipts or fixture-only actions are installed.
The starting sheets explicitly own the printed CL14 Ninpo source features.
"""
import json
from pathlib import Path

import pytest

from tests.worker2_support import fixture, settle, reload, turn, OWNER, FOE

NINPO = "tianxia.subpath.qi.ninpo_adept.feature."
VANISH = NINPO + "vanishing_technique"
FEATURES = [NINPO + "shadow_step", NINPO + "smoke_veil", NINPO + "hidden_strike", VANISH]
TRUE_SIGHT_FEATURES = ["TAL_THE_HIDDEN_EYE_DISCERN_ILLUSIONS",
                       "TAL_THE_HIDDEN_EYE_PIERCING_SENSES", "TAL_THE_HIDDEN_EYE_TRUE_SIGHT"]
ROOT = Path(__file__).resolve().parents[1]


def held(actor, name):
    return [c for c in actor.conditions.values() if c.condition_id == "condition:typed." + name]


def setup(tmp_path, talents=(), **kwargs):
    combat, table, mid = fixture(tmp_path, talents, cl=14, owner_features=FEATURES,
        owner_path="Qi Cultivation", foe_position={"x": 4, "y": 5},
        battlefield_transform=lambda arena: arena.update(terrain_regions=[]), **kwargs)
    # Keep the complete CL14 progression. Choose the printed non-displacing
    # rider through a native setting, so attack tests keep the foe's Reactions.
    settle(table, mid, offered(combat, mid, lambda s: s.endswith(".ninpo.hidden_strike.vanish")).candidate_id)
    return combat, table, mid


def is_vanishing(source_id):
    # Structured id: the native Vanishing Technique action (authority mechanic id), never its printed label.
    return str(source_id).endswith(".feature.vanishing_technique")


def offered(combat, mid, match, *, target=None, at=None):
    """The offered candidate whose source id the predicate accepts."""
    engine = combat._load_session(mid).engine
    rows = [c for c in engine.legal_candidates() if match(str(c.source_definition_id))
            and (target is None or c.target_ids == (target,))
            and (at is None or (c.destination is not None and (c.destination.x, c.destination.y) == at))]
    assert rows, "no offered candidate matched the source id"
    return rows[0]


def offered_ids(combat, mid):
    engine = combat._load_session(mid).engine
    return [str(c.source_definition_id) for c in engine.legal_candidates()]


def activate(combat, table, mid):
    settle(table, mid, offered(combat, mid, is_vanishing).candidate_id)


def test_source_and_dynamic_runtime_dependencies():
    authority = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    row = authority["mechanics"][VANISH]
    assert row["mechanic_id"] == VANISH
    assert row["activation"]["economy"] == "bonus_action"
    assert row["cost"] == [[{"resource": "qi", "amount": 5, "amount_formula": None}]]
    assert row["duration"] == {"kind": "minutes", "amount": 1, "concentration": True}
    assert row["use_limit"] == "text:once per scene"
    assert [(e["type"], e["applies_to"], e["condition"], e["duration"]) for e in row["effects"]] == [
        ("condition", "self", "invisible", "one_minute"),
        ("disadvantage", "self", "none", "special"),
        ("advantage", "self", "none", "concentration"),
    ]
    assert [e["on"] for e in row["effects"]] == ["", "Opportunity Attacks against you", "Stealth checks"]
    # Literal declarations for the publication export's dynamic compiler inputs.
    for path in ("authority/Tianxia_Typed_Mechanics_Authority_R1.json",
                 "combat/rules/feature_blocks.json", "combat/rules/feature_blocks.d/tabik.json",
                 "combat/rules/typed_conditions.json", "combat/rules/concentration.json",
                 "combat/rules/senses.json", "combat/rules/terrain.json"):
        assert isinstance(json.loads((ROOT / path).read_text()), dict)












