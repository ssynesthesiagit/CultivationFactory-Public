from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from canonical_catalog import CanonicalCatalogAuthorityService


ROOT = Path(__file__).resolve().parents[1]


def _talent(service: CanonicalCatalogAuthorityService, talent_id: str) -> dict[str, Any]:
    return next(
        row for row in service.list_talents()["records"]
        if row["canonical_talent_id"] == talent_id
    )


def _disposition(projection: dict[str, Any], talent_id: str) -> dict[str, Any]:
    return next(
        row for row in projection["talent_dispositions"]
        if row["canonical_talent_id"] == talent_id
    )


def _project(
    service: CanonicalCatalogAuthorityService,
    talent_id: str,
    *,
    target_cl: int,
    acquired_aspect_ids: Iterable[str] | None = None,
    existing_talent_ids: Iterable[str] = (),
    structural_authority_ids: Iterable[str] = (),
) -> dict[str, Any]:
    talent = _talent(service, talent_id)
    aspects = list(acquired_aspect_ids or [talent["owning_canonical_aspect_id"]])
    projection = service.creator_projection_for_initial_creation(
        target_cl=target_cl,
        acquired_aspect_ids=aspects,
        existing_talent_ids=list(existing_talent_ids),
        structural_authority_ids=list(structural_authority_ids),
    )
    return _disposition(projection, talent_id)


def _missing_reasons(disposition: dict[str, Any]) -> list[str]:
    return [row["owner_reason"] for row in disposition["prerequisite_evaluation"]["blocking_failures"]]


def test_air_stunt_and_sparrows_path_bible_prerequisite():
    # Bible prints "CL 5+ (*Wall Stunt*)" for both; the old compendium
    # chain (Sparrow's Path also needing Air Stunt at CL 7+) is gone.
    service = CanonicalCatalogAuthorityService(ROOT)

    for talent_id in ("TAL_ATHLETICS_AIR_STUNT", "tianxia.talent.athletics.air_stunt_sparrow_s_path_realm_evolution#sparrow_s_path"):
        missing = _project(service, talent_id, target_cl=5)
        assert missing["selectable_now"] is False, talent_id
        assert missing["disposition"] == "locked_by_prerequisite_talent", talent_id
        assert "Requires prerequisite Talent Wall Stunt." in _missing_reasons(missing), talent_id

        ready = _project(
            service,
            talent_id,
            target_cl=5,
            existing_talent_ids=["tianxia.talent.athletics.wall_stunt_sure_grip_technique"],
        )
        assert ready["selectable_now"] is True, talent_id


def test_earth_shattering_slam_bible_prerequisite_is_cl_only():
    # Bible prints only "CL 5+"; the compendium's Berserker Aspect and
    # prerequisite-talent requirements are not printed and do not apply.
    service = CanonicalCatalogAuthorityService(ROOT)
    talent_id = "tianxia.talent.wrestling.suplexes_joint_locks_soul_clinching"

    low = _project(service, talent_id, target_cl=4)
    assert low["selectable_now"] is False
    assert "Requires Cultivation Level 5+." in _missing_reasons(low)

    ready = _project(service, talent_id, target_cl=5)
    assert ready["selectable_now"] is True


def test_cyclone_cut_bible_cl_and_true_name_unparsed_line_stays_text():
    service = CanonicalCatalogAuthorityService(ROOT)

    cyclone_id = "tianxia.talent.dual_wielding.cyclone_cut_realm_evolution"
    cyclone = _talent(service, cyclone_id)
    assert [row["body"] for row in cyclone["prerequisite_clauses"]] == ["CL 5+"]
    assert cyclone["prerequisite_clauses"][0]["scope"] == "acquisition"
    cyclone_low = _project(service, cyclone_id, target_cl=4)
    assert cyclone_low["selectable_now"] is False
    assert "Requires Cultivation Level 5+." in _missing_reasons(cyclone_low)
    assert _project(service, cyclone_id, target_cl=5)["selectable_now"] is True

    # True Name's printed line mixes an execution clause the typed form
    # cannot express, so the line stays as text and is not enforced
    # beyond the printed CL 17+ minimum.
    true_name_id = "tianxia.talent.ink.true_name_calligraphy"
    true_name = _talent(service, true_name_id)
    assert true_name["prerequisite_clauses"] == []
    assert "Immortal Scripture" in true_name["raw_prerequisite_text"]
    assert not any(
        row["kind"] == "talent" for row in true_name["typed_prerequisites"]
    )

    true_name_low = _project(service, true_name_id, target_cl=16)
    assert true_name_low["selectable_now"] is False
    assert "Requires Cultivation Level 17+." in _missing_reasons(true_name_low)
    assert _project(service, true_name_id, target_cl=17)["selectable_now"] is True


def test_representative_bible_prerequisite_chains():
    service = CanonicalCatalogAuthorityService(ROOT)
    cases = [
        ("tianxia.talent.death.deathless_guard_corpse_command", 5, "tianxia.talent.death.corpse_servant_corpse_command"),
        ("tianxia.talent.equipment.breath_aligned_armor", 5, None),
        ("tianxia.talent.axes.shield_wall_splitter_gate_splitting_blow_split", 5, None),
        ("tianxia.talent.shield.foundation_deflections_rescue_arts#foundation_deflections", 5, None),
        ("tianxia.talent.force.invisible_mountain_rampart_of_still_air_meridian_of_impact", 10, None),
    ]
    for talent_id, printed_cl, prerequisite_id in cases:
        low = _project(service, talent_id, target_cl=printed_cl - 1)
        assert low["selectable_now"] is False, talent_id
        assert f"Requires Cultivation Level {printed_cl}+." in _missing_reasons(low), talent_id
        if prerequisite_id is None:
            assert _project(service, talent_id, target_cl=printed_cl)["selectable_now"] is True, talent_id
        else:
            missing = _project(service, talent_id, target_cl=printed_cl)
            assert missing["selectable_now"] is False, talent_id
            assert any(
                prerequisite_id == row.get("target_id")
                for row in missing["prerequisite_evaluation"]["blocking_failures"]
            ), talent_id
            ready = _project(
                service,
                talent_id,
                target_cl=printed_cl,
                existing_talent_ids=[prerequisite_id],
            )
            assert ready["selectable_now"] is True, talent_id


def test_all_prerequisite_clauses_come_from_printed_bible_lines():
    # Replaces the compendium field-scope census (47 flagged source
    # fields): clauses are now built only from printed Bible lines.
    service = CanonicalCatalogAuthorityService(ROOT)
    for talent in service.list_talents()["records"]:
        for clause in talent["prerequisite_clauses"]:
            assert clause["label"] == "Prerequisite", talent["canonical_talent_id"]
            assert clause["scope_basis"] in {
                "printed_bible_prerequisite_line",
                "printed_bible_prereq_paren",
                "printed_bible_bullet_prerequisite",
            }, (
                talent["canonical_talent_id"],
            )
            assert clause["scope"] == "acquisition", talent["canonical_talent_id"]


def test_unparsed_printed_lines_are_not_enforced_and_never_fail_closed():
    service = CanonicalCatalogAuthorityService(ROOT)
    for talent in service.list_talents()["records"]:
        assert not [
            row for row in talent["typed_prerequisites"]
            if row["kind"] == "unresolved"
        ], talent["canonical_talent_id"]
        assert talent["creator_selectability_can_be_evaluated_safely"] is True
        assert talent["prerequisite_evaluation_status"] == "TYPED"

    meridian = _project(service, "tianxia.talent.chains.heavenly_anchor_meridian_chain_lock_oath_lock_chain_prisoner_s_bell#meridian_chain_lock", target_cl=10)
    assert meridian["selectable_now"] is True
    assert not meridian["prerequisite_evaluation"]["blocking_failures"]

    for talent_id, printed_cl in (
        ("tianxia.talent.beastmastery.pack_encirclement_shared_guard", 10),
        ("tianxia.talent.the_hidden_eye.analysis_coordination_awareness_evolutions#detect_surface_thoughts", 5),
        ("tianxia.talent.iron_fist.medicine_of_the_closed_gate_meridian_prereq_medicine_proficiency_1_min_dc_15_medicine", 5),
    ):
        talent = _talent(service, talent_id)
        assert talent["creator_selectability_can_be_evaluated_safely"] is True
        assert talent["prerequisite_evaluation_status"] == "TYPED"
        assert _project(service, talent_id, target_cl=printed_cl)["selectable_now"] is True


def test_heart_of_the_spear_bible_prerequisite():
    # Bible prints only "CL 5+"; the compendium's structural Spear-Heart
    # authority and use-condition partition are not printed.
    service = CanonicalCatalogAuthorityService(ROOT)
    talent_id = "tianxia.talent.spear.heart_of_the_spear_stance_evolution"
    talent = _talent(service, talent_id)
    assert [row["body"] for row in talent["prerequisite_clauses"]] == ["CL 5+"]

    low = _project(service, talent_id, target_cl=4)
    assert low["selectable_now"] is False
    assert "Requires Cultivation Level 5+." in _missing_reasons(low)
    assert _project(service, talent_id, target_cl=5)["selectable_now"] is True


def test_court_of_the_four_winds_printed_cl10_prerequisite_blocks():
    # New case: Bible prints "CL 10+, *Breath Beyond the Skin*" where the
    # old compendium line required CL 12+. The printed line governs.
    service = CanonicalCatalogAuthorityService(ROOT)
    talent_id = "tianxia.talent.air.court_of_the_four_winds_air_domain"

    low = _project(
        service,
        talent_id,
        target_cl=9,
        existing_talent_ids=["TAL_AIR_BREATH_BEYOND_THE_SKIN"],
    )
    assert low["selectable_now"] is False
    assert "Requires Cultivation Level 10+." in _missing_reasons(low)

    missing = _project(service, talent_id, target_cl=10)
    assert missing["selectable_now"] is False
    assert missing["disposition"] == "locked_by_prerequisite_talent"
    assert "Requires prerequisite Talent Breath Beyond the Skin." in _missing_reasons(missing)

    ready = _project(
        service,
        talent_id,
        target_cl=10,
        existing_talent_ids=["TAL_AIR_BREATH_BEYOND_THE_SKIN"],
    )
    assert ready["selectable_now"] is True


def test_anvil_remembers_blocks_without_apprentices_anvil():
    # Bible bullet prints "(*Apprentice's Anvil*)" (form c) under a CL 10+
    # heading prerequisite; the printed bullet prerequisite blocks a pick
    # without Apprentice's Anvil.
    service = CanonicalCatalogAuthorityService(ROOT)
    talent_id = "tianxia.talent.blacksmith.anvil_remembers_the_disciple"
    prerequisite_id = "tianxia.talent.blacksmith.apprentice_s_anvil"

    missing = _project(service, talent_id, target_cl=10)
    assert missing["selectable_now"] is False
    assert missing["disposition"] == "locked_by_prerequisite_talent"
    assert any(
        prerequisite_id == row.get("target_id")
        for row in missing["prerequisite_evaluation"]["blocking_failures"]
    )

    ready = _project(
        service,
        talent_id,
        target_cl=10,
        existing_talent_ids=[prerequisite_id],
    )
    assert ready["selectable_now"] is True
