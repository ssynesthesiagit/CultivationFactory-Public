from character_creation.production_release import CharacterProductionReleaseAdapter


def test_stable_production_authority_ignores_isolated_copy_paths():
    common = {
        "factory_version": "HF05ZVK-R1H",
        "health": "READY",
    }
    manual = {
        **common,
        "factory_root": r"F:\fixture\manual\vendor\factory",
        "fixture_path": r"F:\fixture\manual\vendor\factory\fixture",
    }
    standard = {
        **common,
        "factory_root": r"F:\fixture\standard\vendor\factory",
        "fixture_path": r"F:\fixture\standard\vendor\factory\fixture",
    }

    stable_manual = CharacterProductionReleaseAdapter._stable(manual)
    stable_standard = CharacterProductionReleaseAdapter._stable(standard)

    assert stable_manual == stable_standard == common
    assert CharacterProductionReleaseAdapter._stable(
        {**standard, "factory_version": "different-authority"}
    ) != stable_manual

    nested_manual = {"authority_readiness": {"factory": manual}}
    nested_standard = {"authority_readiness": {"factory": standard}}
    assert CharacterProductionReleaseAdapter._stable(nested_manual) == CharacterProductionReleaseAdapter._stable(nested_standard)
    assert CharacterProductionReleaseAdapter._stable(
        {"authority_readiness": {"factory": {**standard, "factory_version": "different-authority"}}}
    ) != CharacterProductionReleaseAdapter._stable(nested_manual)


def test_structure_aware_release_identity_retains_mechanics_but_ignores_package_runtime_ids():
    first = {
        "mechanics": {"path": "tianxia.aspect.air", "selected_id": "talent-a", "id": "mechanic-a"},
        "portable_audit": {"package_identity": {"id": "pkg-a"}, "status": "VERIFIED"},
    }
    second = {
        "mechanics": {"path": "tianxia.aspect.dark", "selected_id": "talent-a", "id": "mechanic-a"},
        "portable_audit": {"package_identity": {"id": "pkg-b"}, "status": "VERIFIED"},
    }
    assert CharacterProductionReleaseAdapter._stable(first) != CharacterProductionReleaseAdapter._stable(second)
    assert CharacterProductionReleaseAdapter._stable(first)["portable_audit"] == CharacterProductionReleaseAdapter._stable(second)["portable_audit"]
