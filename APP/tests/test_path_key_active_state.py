"""Authority Path state must not turn unacquired Paths into combat requirements."""
from app.core import Database, FoundryError, Settings
from combat.factory_compiler import compile_character
from non_sphere_authority import NonSphereAuthorityService
from path_keys import sheet_path_ids, sheet_path_keys
from tests.h1_support import ROOT, sheet
from tests.ns1r_evidence_helpers import install_authority_test_pack
from tests.path_key_support import BODY, QI, path_key
from tests.void_family_support import insert_project

import pytest


def test_real_state_only_demands_keys_for_held_paths(tmp_path):
    settings = Settings.from_env(ROOT, tmp_path / "data")
    settings.ensure_dirs()
    db = Database(settings)
    db.migrate()
    service = NonSphereAuthorityService(db)
    install_authority_test_pack(db, service)
    project = "active-path-key"
    insert_project(db, project, 1)
    service.initialize_for_project(project, target_cl=1, path_ids=[QI], method_id="METHOD-001")
    state = NonSphereAuthorityService(db).get_state(project)
    rows = state["paths"]
    assert [row["path_id"] for row in rows if row["status"] == "ACTIVE"] == [QI]
    assert len([row for row in rows if row["status"] == "DORMANT"]) == 2

    owner = sheet([], cl=1, name="Path-key reader")
    owner["path_and_subpath"] = {"paths": rows}
    assert sheet_path_ids(owner) == (QI, (QI,))
    assert sheet_path_keys(owner) == {QI: path_key(QI)}
    # Force the AC matcher to read every held key, just as the affected combats do.
    owner["ability_scores_and_statistics"]["armor_class"] = {"base_value": 14}
    assert compile_character(owner, actor_id="actor:factory.active-path")["actor_template"]

    # The primary Path's stored key is projected on identity, not its NS1R row.
    del owner["identity"]["key_ability"]
    with pytest.raises(FoundryError) as missing:
        compile_character(owner, actor_id="actor:factory.active-path")
    assert missing.value.code == "PATH_KEY_ABILITY_MISSING"
    assert missing.value.details["path_id"] == QI

    # A second real ACTIVE row uses its own recorded key, and a Grow row with
    # no status is also held. Neither may evade the missing-key check.
    insert_project(db, project + "-multi", 2)
    service.initialize_for_project(project + "-multi", target_cl=2, path_ids=[QI, BODY])
    multi = NonSphereAuthorityService(db).get_state(project + "-multi")
    owner["identity"]["key_ability"] = path_key(QI)
    owner["path_and_subpath"] = {"paths": multi["paths"]}
    body = next(row for row in multi["paths"] if row["path_id"] == BODY)
    assert body["status"] == "ACTIVE"
    body["key_ability"] = path_key(BODY)
    assert sheet_path_keys(owner) == {QI: path_key(QI), BODY: path_key(BODY)}
    del body["key_ability"]
    with pytest.raises(FoundryError) as missing:
        sheet_path_keys(owner)
    assert missing.value.code == "PATH_KEY_ABILITY_MISSING"
    assert missing.value.details["path_id"] == BODY
    del body["status"]
    body["key_ability"] = path_key(BODY)
    assert sheet_path_keys(owner) == {QI: path_key(QI), BODY: path_key(BODY)}
    del body["key_ability"]
    with pytest.raises(FoundryError) as missing:
        sheet_path_keys(owner)
    assert missing.value.code == "PATH_KEY_ABILITY_MISSING"
    assert missing.value.details["path_id"] == BODY
