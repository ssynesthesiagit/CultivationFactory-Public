"""Regression checks for Chain Body guidance after its triggers became automated."""
import json
from pathlib import Path

from combat.factory_compiler import compile_character
from tests.test_riders_c7 import sheet


CHAIN = "tianxia.subpath.body.heaven_binding_chain_body.feature."


def test_printed_tether_removal_and_release_are_both_present_and_automated():
    source = Path(__file__).parents[1] / "authority/typed_mechanics/reviewed_final.d/riders_c7.json"
    mechanics = json.loads(source.read_text(encoding="utf-8"))["mechanics"]

    integration = mechanics[
        "tianxia.subpath.body.heaven_binding_chain_body.feature.chain_body_integration"
    ]["riders"]
    network = mechanics[
        "tianxia.subpath.body.heaven_binding_chain_body.feature.thousand_link_meridian_network"
    ]["riders"]
    prison = mechanics[
        "tianxia.subpath.body.heaven_binding_chain_body.feature.heaven_binding_prison"
    ]["riders"]

    guidance = " ".join(integration + network + prison).lower()
    integration_text = " ".join(integration)
    prison_text = " ".join(prison)
    # Exact shipped prose (12+ words each), so tools/public_test_redact.py keeps this check local: the public mirror
    # scrambles prose and would make the short phrases above run against pseudo-words.
    assert ("A Tether also ends when you willingly end it (the free End one Meridian Tether action) "
            "or when an effect that severs cultivation bindings removes it.") in integration_text, integration_text
    assert ("Refined Iron Fist and Heavenly Fist apply to the integrated Chain Weapon through their own "
            "integrated-weapon rules") in integration_text, integration_text
    assert ("temporary barriers, unattended objects and Formation Anchors in it take one 4d8 Force damage packet "
            "when it appears") in prison_text, prison_text
    assert ("its central Anchor (AC equal to your Cultivation Save DC, Hit Points 5 x CL, Resistance to Bludgeoning, "
            "Piercing and Slashing, Immunity to Poison and Psychic)") in prison_text, prison_text
    # Severance and the prison's own effects are not left to the GM. The prison's spatial-movement exit check keeps its
    # printed clause and printed outcome (Solar review 4F16R: dropping the clause lost the rule from the record).
    assert "the gm must" not in guidance
    assert ("spatial movement out of the prison needs one Cultivation Check against your Cultivation Save DC "
            "before it resolves, and a failure is the Failed Spatial Movement rule") in prison_text, prison_text
    assert "stays where it was" in prison_text and "costs are still spent" in prison_text, prison_text

    # Automated clauses are no longer GM-ruled and must not say the table does not do them.
    drag = " ".join(mechanics[CHAIN + "drag_the_heavens"]["riders"])
    automated = {
        "Chain-Body Integration": integration_text,
        "Drag the Heavens": drag,
        "Heaven-Binding Prison": prison_text,
        "Thousand-Link Meridian Network": " ".join(network),
    }
    for name, text in automated.items():
        assert "(GM)" not in text, (name, text)
        assert "the table does not" not in text.lower(), (name, text)
    assert "the table offers Opportunity Attacks only" not in " ".join(network)

    # The release mechanic itself exists in this fight's compiled options (not only in the wording).
    bundle = compile_character(sheet([CHAIN + "chain_body_integration"]), actor_id="actor:factory.c7guidance")
    assert any(action["source_definition_id"].endswith(".release_meridian_tether")
               for action in bundle["action_catalog"])


def test_public_chain_body_tests_do_not_read_git_history():
    # Rule 16: history audits live only in the local-only file, never in a public-CI test module.
    public = Path(__file__).parent / "test_mgr_t14_heaven_binding_chain_body_floor58.py"
    text = public.read_text(encoding="utf-8")
    assert "git cat-file" not in text and "git archive" not in text
    assert "CF_CHAIN_HISTORY_AUDIT" not in text
