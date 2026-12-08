"""Shared Kensei feature ids and delivery helpers for the Redokensei tests.

Copied (one copy) from the donor test modules moved to reference/addons/tests,
so their remaining APP importers (test_redokensei_disarm_target.py and
test_redokensei_flow_scopes.py) keep the same feature ids and Measured-hit
delivery without importing a moved test module.
"""
from combat.canonical import canonical_sha256
from tests.a2_body_subpaths_3_support import seal

KENSEI = "tianxia.subpath.body.kensei.feature."
BLADE = KENSEI + "blade_fist"
CHOICE = "choice:needle.severing_palm"
HIT = "choice:needle.blade_fist"
IRON = "tianxia.path.body_refining.feature.iron_fist"
REFINED = "tianxia.path.body_refining.feature.refined_iron_fist"
HEAVENLY = "tianxia.path.body_refining.feature.heavenly_fist"
KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao", "name": "Dao", "quantity": 1}]}}


def delivery(bundles):
    seal(bundles[0], "Measured hit", [
        {"type": "attack", "attack_kind": "unarmed",
         "on_hit": [{"type": "damage", "flat": 1, "damage_types": ["bludgeoning"],
                     "applies_to": "target"}]}],
         target="HOSTILE_ENTITY", numbers={"cl": 18, "pb": 6,
         "save_dc": 50, "attack_bonus": 100, "key_mod": 4})
    bundles[0]["action_catalog"][-1]["parameters"]["free_primary"] = True
    seal(bundles[2], "Maintained technique", [], economy="NONE")
    bundles[2]["action_catalog"][-1]["parameters"]["free_primary"] = True
    bundles[2]["action_catalog"][-1]["parameters"]["typed"]["duration"] = {
        "kind": "minutes", "amount": 1, "concentration": True}
    for bundle in (bundles[0], bundles[2]):
        bundle.pop("bundle_sha256", None)
        bundle["bundle_sha256"] = canonical_sha256(bundle)


def palm(combat, table, mid, choice="flow"):
    from tests.worker2_support import FOE, candidate, settle
    return settle(table, mid, candidate(combat, mid, "Measured hit", target=FOE).candidate_id,
                  choices={CHOICE: choice})
