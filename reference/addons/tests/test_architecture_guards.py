"""Combat architecture ratchet. Exceptions are debt, never permission for new sites.

Static checks cover source registrations/imports/patches; service fights cover
actual saved values, and an all-authority compiler sweep covers dynamic action IDs.
Runtime checks are bounded samples, not proof of every ability's execution path.
"""
from __future__ import annotations

from tests.hook_docs import catalogue

import ast
import copy
import functools
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import pytest

from tests.rider_text_support import RIDER_INTERNAL_ID, rider_problems

APP = Path(__file__).resolve().parents[1]
CORE = ("typed_executor", "typed_reactions", "factory_compiler", "zones", "summons",
        "tabletop_service", "gate5_service")

PATCH_DEBT = Counter()

# Existing private API dependencies. Each entry is one symbol at one import site;
# remove by extracting a public shared helper with named consumers, then changing
# these callers. Repeat-save, Needle, docket-duration and weapon-action dependencies
# now use public helpers.
#
# Empty on purpose: every site is resolved, so a new one is a failure, not debt.
# The helpers these callers needed are public now and name their consumers in their
# module docstrings (warleader, formations, formation_talents, mount_guard,
# shield_faces, tabik_dark, tabik_scoundrel, end_effect, d20_rewrite_rules,
# d20_rewrite_fate, d20_floor). Do not add an entry to silence a new call: give the
# owning module a public, documented function and call that instead.
PRIVATE_DEBT = Counter()

# All current hook contracts are documented. Keep this explicit empty allow-list
# rather than admitting an undocumented future hook by default.
HOOK_DOC_DEBT = set()

# Feature-block rows declared in two rule files (AUTO14f1). Each is named debt, never permission for a new one: the
# later-sorting file's row is the one combat/typed_reactions.py keeps, so the earlier file's row is dead weight.
# Remove an entry by folding the two rows into the one file that should own the mechanic. Four are the same row twice
# (identical apart from the "why" sentence) and cost nothing; two are not, and each note says which lane owns it.
#   TAL_THE_HIDDEN_EYE_PIERCING_SENSES (lock9_modes.json, riders_c15.json), tianxia.talent.pressure_points
#     .falling_gate_seal (lock8_prone.json, riders_c2.json), TAL_VOID_COST_DENYING_NEEDLE (lock7_cost_lock.json,
#     riders_c4.json), tianxia.subpath.body.yamabushi.feature.stone_skin (feature_blocks.json, riders_c7.json): the
#     same block with the same fields; stone_skin only lists its two defenses in the other order. Keep one file's row.
#   tianxia.subpath.qi.black_sea_leviathan_womb.feature.inner_sea_awakening (feature_blocks.json, subpaths.json): the lost
#     row is a "defense" block granting Resistance to Cold and the kept one is a different block
#     (black_sea_leviathan_womb), so that Resistance is silently dropped. A real loss, in the Black Sea Leviathan
#     subpath's scope, not Hunger's: reported to the owning lane rather than folded in here.
#   TAL_BEASTMASTERY_MEAT_SHIELD (auto_h3.json, zz_h2.json): the lost shield_face row was superseded by the redirect row,
#     which says so in its own "why"; delete the stale shield_face row from auto_h3.json.
FEATURE_BLOCK_DUPLICATE_DEBT = {
    "TAL_THE_HIDDEN_EYE_PIERCING_SENSES",
    "tianxia.talent.pressure_points.falling_gate_seal",
    "TAL_VOID_COST_DENYING_NEEDLE",
    "tianxia.subpath.body.yamabushi.feature.stone_skin",
    "tianxia.subpath.qi.black_sea_leviathan_womb.feature.inner_sea_awakening",
    "TAL_BEASTMASTERY_MEAT_SHIELD",
}

# These modules already export helpers but do not describe their shared contract.
# Remove each exception by documenting the actual consumers and public API.
SHARED_DOC_DEBT = set()

# Compiler weapon talents predate plug-in ownership: move to a weapon compilation
# helper/plug-in via a general seam. Counts freeze today's sites, not just IDs.
# Generic namespace prefixes are not abilities; retain those two conventions.
CORE_ID_DEBT = {
    "factory_compiler": Counter({
        "resource:foundation.": 1, "tianxia.talent.": 2,
        "TAL_DUAL_WIELDING_GREATER_BLADES": 2,
        "TAL_DUAL_WIELDING_AMBIDEXTERITY": 2,
        "TAL_DUAL_WIELDING_PAIRED_RHYTHM": 2,
        "TAL_DUAL_WIELDING_SYNCHRONOUS_ACCURACY": 2,
        "TAL_DUAL_WIELDING_FOLLOWING_STRIKE": 2,
        "TAL_DUAL_WIELDING_TANDEM_OFFENSIVE": 2,
        "TAL_DUAL_WIELDING_TWIN_WEAPON_TRAINING": 2,
        "TAL_FENCING_LUNGE": 1,
    }),
    # Deathless Guard and rider-package construction to their owners through
    # general summon compilation hooks; do not edit saved-fight contracts.
    "summons": Counter({"TAL_DEATH_DEATHLESS_GUARD": 2,
                         "tianxia.talent.beastmastery.mount_training": 1,
                         "BEASTMASTERY_BASE_RIDER_PACKAGE": 2}),
}
ID_PATTERN = re.compile(r"TAL_[A-Z0-9_]+|tianxia\.talent\.|foundation\.|[A-Z0-9_]+_BASE_[A-Z0-9_]+")


def _imports(tree):
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name.split('.')[0]] = alias.name if alias.asname else alias.name.split('.')[0]
        elif isinstance(node, ast.ImportFrom):
            module = ("combat.ext." + (node.module or "")) if node.level == 1 else (node.module or "")
            if node.level == 2:
                module = "combat." + (node.module or "")
            for alias in node.names:
                aliases[alias.asname or alias.name] = module.rstrip(".") + "." + alias.name
    return aliases


def _qualified(node, aliases):
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return _qualified(node.value, aliases) + "." + node.attr
    return ast.unparse(node)


def patch_sites(tree):
    """Find imported core writes and method replacements, including simple aliases.

    Instance state writes are legal. A callable assigned to an engine method is
    not. This is a source ratchet, not a security sandbox for arbitrary Python.
    """
    aliases = _imports(tree)
    engine_names = {"engine", "engine_type", "self"}
    class_names = {"engine_type"}
    functions = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Name, ast.Attribute)):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    aliases[target.id] = _qualified(node.value, aliases)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == "type":
            for target in node.targets:
                if isinstance(target, ast.Name):
                    engine_names.add(target.id)
                    class_names.add(target.id)

    def is_patch(target, value):
        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Attribute) and target.value.attr == "__dict__" and isinstance(target.slice, ast.Constant) and isinstance(target.slice.value, str):
            target = ast.Attribute(value=target.value.value, attr=target.slice.value, ctx=ast.Store())
        if not isinstance(target, ast.Attribute):
            return False
        base = _qualified(target.value, aliases)
        imported_core = base.startswith("combat.") and not base.startswith("combat.ext.")
        callable_value = (isinstance(value, ast.Lambda) or
                          isinstance(value, ast.Attribute) and (value.attr in functions or _qualified(value, aliases).startswith("combat.") or value.attr.startswith('_') and _qualified(value.value, aliases) in engine_names) or
                          isinstance(value, ast.Name) and (_qualified(value, aliases) in functions or _qualified(value, aliases).startswith("combat.")) or
                          isinstance(value, ast.Call) and _qualified(value.func, aliases).endswith("MethodType"))
        engine = base in engine_names or base.endswith(".engine")
        return imported_core or base in class_names or base.startswith("type(engine)") or engine and callable_value

    sites = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if is_patch(target, node.value):
                    sites.append((ast.unparse(target), node.lineno))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "setattr" and len(node.args) == 3 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
            target = ast.Attribute(value=node.args[0], attr=node.args[1].value, ctx=ast.Store())
            if is_patch(target, node.args[2]):
                sites.append((ast.unparse(target), node.lineno))
    return sites


def private_sites(tree, trees):
    aliases = _imports(tree)
    sites = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                qualified = aliases.get(alias.asname or alias.name, "")
                parts = qualified.split('.')
                if len(parts) == 4 and parts[:2] == ["combat", "ext"] and parts[2] in trees:
                    if alias.name.startswith('_'):
                        sites.append((parts[2], alias.name, node.lineno))
                    if alias.name == '*':
                        sites.append((parts[2], '*', node.lineno))
        elif isinstance(node, ast.Attribute):
            parts = _qualified(node, aliases).split('.')
            if len(parts) == 4 and parts[:2] == ["combat", "ext"] and parts[2] in trees and parts[3].startswith('_'):
                sites.append((parts[2], parts[3], node.lineno))
    return sites


@functools.cache
def _trees():
    """Parse every plug-in once per test session. Guards read these trees and must never mutate them."""
    return {p.stem: ast.parse(p.read_text(encoding="utf-8")) for p in sorted((APP / "combat/ext").glob("*.py"))}


def _ratchet(found, allowed, remedy):
    extra = Counter(key for key, _ in found) - allowed
    assert not extra, remedy + "\n" + "\n".join(f"{key}: line {line}" for key, line in found if key in extra)
    stale = allowed - Counter(key for key, _ in found)
    assert not stale, f"Remove resolved exceptions from the commented allow-list: {dict(stale)}"


def test_no_runtime_core_patching():
    found = [((name + ".py", target), line) for name, tree in _trees().items() for target, line in patch_sites(tree)]
    _ratchet(found, PATCH_DEBT, "Do not patch engine/core methods. Use a general, documented seam or default-inert hook.")


def test_private_plugin_dependencies():
    trees = _trees()
    found = [((name + ".py", module, symbol), line) for name, tree in trees.items() for module, symbol, line in private_sites(tree, trees)]
    _ratchet(found, PRIVATE_DEBT, "Move cross-plugin private helpers to a public shared API with a docstring naming its consumers.")


def test_shared_helper_documentation():
    trees = _trees()
    missing = set()
    for tree in trees.values():
        for qualified in _imports(tree).values():
            parts = qualified.split('.')
            if len(parts) != 4 or parts[:2] != ["combat", "ext"] or parts[2] not in trees or parts[3].startswith('_'):
                continue
            source = trees[parts[2]]
            functions = {n.name for n in source.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            if parts[3] in functions and "shared" not in (ast.get_docstring(source) or "").lower():
                missing.add(parts[2])
    assert missing == SHARED_DOC_DEBT, f"Document shared helper modules and their consumers; remove resolved exceptions. New: {missing - SHARED_DOC_DEBT}; stale: {SHARED_DOC_DEBT - missing}"


def registrations(trees):
    found = defaultdict(list)
    for name, tree in trees.items():
        aliases = _imports(tree)
        constants = {n.targets[0].id: n.value.value for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            kind = _qualified(node.func, aliases)
            if kind not in ("combat.ext..hook", "combat.ext..effect", "combat.ext.hook", "combat.ext.effect"):
                continue
            value = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg in ("name", "point")), None)
            resolved = value.value if isinstance(value, ast.Constant) else constants.get(value.id) if isinstance(value, ast.Name) else None
            assert isinstance(resolved, str), f"{name}.py:{node.lineno}: use a statically named hook/effect so ownership can be audited"
            found[(kind.rsplit('.', 1)[-1], resolved)].append(f"{name}.py:{node.lineno}")
    return found


def test_ai_policy_enrichment_has_a_public_default_inert_contract():
    doc = catalogue()
    assert 'ai_policy_enrichment(policy, sheet)' in doc
    assert 'None is default-inert and leaves the base policy unchanged' in doc


def test_hook_documentation_and_unique_effects():
    trees = _trees()
    documented = set(re.findall(r"\b([a-z][a-z0-9_]*)\([^\n)]*\)", catalogue()))
    missing = set()
    for (kind, name), sites in registrations(trees).items():
        if kind == "hook":
            if name not in documented:
                missing.add(name)
                assert name in HOOK_DOC_DEBT, f"{sites}: document hook {name!r} in a file under combat/ext/hook_docs/ (arguments, return, default-inert behaviour)"
        else:
            assert len(sites) == 1, f"Effect {name!r} has duplicate owners {sites}; extend one implementation instead of overwriting its registry entry"
    assert missing == HOOK_DOC_DEBT, "Remove newly documented hooks from HOOK_DOC_DEBT"


def test_prefight_technique_start_context_is_documented():
    contract = catalogue()
    prefight = (APP / "combat/prefight.py").read_text()
    if re.search(r'ext\.run\(["\']technique_start["\']', prefight):
        contract_entry = re.search(r"(?ms)^  technique_start\(.*?(?=^  [a-z][a-z0-9_]*\(|\Z)", contract)
        assert contract_entry, "Document the technique_start hook contract in combat/ext/__init__.py"
        contract_text = " ".join(contract_entry.group().split())
        assert "prefight.py" in contract_text and "match is being constructed" in contract_text, (
            "technique_start runs during pre-fight match construction; document that context"
        )
        assert "no action intent" in contract_text and "event hooks are suppressed by cast_all" in contract_text, (
            "Document that pre-fight technique_start has no action intent and cast_all suppresses event hooks"
        )


def core_id_sites(tree):
    docstrings = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str)}
    return [(n.value, n.lineno) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings and ID_PATTERN.search(n.value)]


@pytest.mark.parametrize("module", CORE)
def test_core_has_no_new_ability_special_cases(module):
    tree = ast.parse((APP / "combat" / (module + ".py")).read_text())
    found = core_id_sites(tree)
    _ratchet(found, CORE_ID_DEBT.get(module, Counter()), f"combat/{module}.py: put ability-specific IDs/behavior in a plugin or typed data; add only general documented seams to core.")


def assert_canonical_saved_state(state):
    from combat.canonical import canonical_bytes
    try:
        canonical_bytes(state)
    except ValueError as exc:
        pytest.fail(f"Saved fight state must be JSON-canonical: {exc}. Persist integer ticks/strings, not floats or Python objects.")


@pytest.mark.parametrize("seed", ["Q1-SAVED-1", "Q1-SAVED-2", "Q1-SAVED-3"])
def test_ai_saved_state_is_canonical_after_commit_and_reload(tmp_path, seed):
    from combat.gate5_service import CombatService
    from tests.test_auto_docket import _sheet, DARK
    import zipfile
    # Factory fixtures own real plug-in rows; no portable owner archives needed.
    talents = DARK if seed.endswith("1") else ["TAL_FENCING_FEINT", "TAL_FENCING_EXPERT_FEINT", "TAL_FENCING_FACE_STRIKE"]
    spheres = ["tianxia.sphere.dark"] if seed.endswith("1") else ["tianxia.sphere.fencing"]
    for project in ("left", "right"):
        folder = tmp_path / "portable_characters" / project
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(_sheet(talents, spheres)))
    service = CombatService(APP, tmp_path)
    view = service.create_factory_match(project_ids=["left"], opponent_actor_ids=["actor:factory.right"], match_seed=seed, maximum_rounds=3)
    match_id = view["match_id"]
    for _ in range(120):
        view = service.local_step(match_id).get("match") or {}
        assert_canonical_saved_state(service._load_session(match_id).engine.state.model_dump(mode="json"))
        # A fresh service exercises the on-disk commit/reload, not a cached view.
        service = CombatService(APP, tmp_path)
        assert_canonical_saved_state(service._load_session(match_id).engine.state.model_dump(mode="json"))
        if (view.get("state") or {}).get("terminal_result"):
            break
    else:
        pytest.fail("Bounded AI canonical-state fight did not terminate; inspect the service/controller before increasing the bound")


def test_activated_ability_state_survives_service_commit_and_reload(tmp_path, monkeypatch):
    from combat.gate4_models import DecisionContext
    from combat.gate5_service import CombatService
    from combat import senses
    from tests.test_auto_docket import _sheet
    import zipfile

    sheet = _sheet(["TAL_THE_HIDDEN_EYE_SIGHT_BEYOND_SIGHT"], ["tianxia.sphere.the_hidden_eye"])
    actors = ["actor:factory.left", "actor:factory.right"]
    for project in ("left", "right"):
        folder = tmp_path / "portable_characters" / project
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(sheet))
    service = CombatService(APP, tmp_path)
    match_id = service.create_factory_match(
        project_ids=["left"], opponent_actor_ids=[actors[1]], match_seed="Q1-ACTIVATED-STATE",
        control_modes={actor: "MANUAL" for actor in actors},
    )["match_id"]
    session = service._load_session(match_id)
    context = DecisionContext.model_validate(service.decision(match_id, session=session)["context"])
    candidate = next(c for c in context.legal_candidates
                     if c.display_name == "Sight Beyond Sight: Blindsight (expend Martial Focus)")
    actor_id = context.active_actor_id
    before = session.engine.state.actors[actor_id]
    assert before.resources[senses.MARTIAL_FOCUS] == 1
    assert not any(c.condition_id == senses.SENSE for c in before.conditions.values())
    captured = []
    append_record = session.store.append_record

    def observe_commit(document):
        # Observe actual resolved state before the persistence COMMIT is written.
        if document["record_type"] == "COMMIT":
            actor = session.engine.state.actors[actor_id]
            marks = [c for c in actor.conditions.values() if c.condition_id == senses.SENSE]
            assert len(marks) == 1 and marks[0].data["sense"] == "blindsight"
            assert marks[0].data["range_ft"] > 0
            assert type(marks[0].data["until_round"]) is int
            assert marks[0].data["until_round"] > session.engine.state.round_number
            assert actor.resources[senses.MARTIAL_FOCUS] == 0
            captured.append(session.engine.state.model_dump(mode="json"))
        return append_record(document)

    monkeypatch.setattr(session.store, "append_record", observe_commit)
    service.submit_intent(match_id, {
        "intent_id": "q1-activate-sight", "decision_id": context.decision_id,
        "candidate_id": candidate.candidate_id, "state_version": context.state_version,
        "actor_id": actor_id, "target_ids": list(candidate.target_ids),
    }, [], None, session=session)
    assert len(captured) == 1, "The activation must reach a real persistence commit"
    restored = CombatService(APP, tmp_path)._load_session(match_id).engine.state.model_dump(mode="json")
    assert restored == captured[0], "Commit/reload must preserve the activated state, not merely canonicalize it"


@pytest.mark.parametrize("weapon", [None, "dao", "gong_jian"])
def test_dynamic_plugin_action_sources_are_unique(monkeypatch, weapon):
    from combat import ext
    from combat.factory_compiler import compile_character, TYPED_AUTHORITY, RESOURCE_IDS
    from tests.test_auto_docket import _sheet
    ext.effects()  # discover all registered owners before installing test observers
    infos = []
    functions = list(ext._HOOKS["compile_actions"])
    basic_infos = []
    basic_functions = list(ext._HOOKS["compile_basic_actions"])
    maneuver_infos = []
    maneuver_functions = list(ext._HOOKS["maneuvers"])
    monkeypatch.setitem(ext._HOOKS, "compile_actions", [lambda info: infos.append(info)])
    monkeypatch.setitem(ext._HOOKS, "compile_basic_actions", [lambda info: basic_infos.append(info)])
    monkeypatch.setitem(ext._HOOKS, "maneuvers", [lambda info: maneuver_infos.append(info)])
    equipment = [] if weapon is None else [{"starting_kit": {"items": [{"item_id": f"tianxia.mortal.weapon.{weapon}"}]}}]
    compile_character(_sheet([], equipment=equipment), actor_id="actor:factory.architecture")
    mechanics = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]
    from combat.typed_reactions import compile_blocks
    info = infos[0]
    from combat.typed_reactions import rules
    owned = set(mechanics) | set(rules()["features"])
    # Include every sphere identifier referenced by an action owner, rather than
    # guessing a slug from a typed row (rows need not carry sphere metadata).
    spheres = {n.value for t in _trees().values() for n in ast.walk(t) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("tianxia.sphere.")}
    info = {**info, "owned_ids": owned, "mechanics": mechanics, "spheres": spheres}
    info["passives"] = compile_blocks(sorted(owned), pb=info["pb"], key_mod=info["numbers"]["key_mod"], cl=info["numbers"]["cl"], saves=info["mods"], resource_ids=RESOURCE_IDS)["passives"]
    maneuver_info = {**maneuver_infos[0], "owned": sorted(owned), "mechanics": mechanics, "spheres": spheres}
    seen = inspect_action_sources(functions, maneuver_functions, info, maneuver_info, basic_functions, basic_infos[0])
    carnage = [source for source, owner in seen.items() if owner == "combat.ext.bodya_berserker"]
    assert carnage and all(source.endswith(".advancing_carnage") for source in carnage)
    if weapon is None:
        # In the all-features fixture another legitimate natural weapon can
        # precede Batter. Check the bare Berserker case in its actual scope,
        # while keeping the exhaustive collision check above.
        bare = {**info, "owned_ids": {"TAL_BERSERKER_ADVANCING_CARNAGE"},
                "spheres": {"tianxia.sphere.berserker"}, "passives": []}
        bare_maneuvers = {**maneuver_info, "owned": ["TAL_BERSERKER_ADVANCING_CARNAGE"],
                          "spheres": {"tianxia.sphere.berserker"}}
        bare_seen = inspect_action_sources(functions, maneuver_functions, bare, bare_maneuvers,
                                           basic_functions, basic_infos[0])
        assert any("batter" in source and owner == "combat.ext.bodya_berserker"
                   for source, owner in bare_seen.items()), "Carnage must inspect compile-phase Batter"
    maneuver_sources = [source for source, owner in seen.items() if owner == "combat.ext.docket_maneuvers"]
    if weapon == "dao":
        assert any(".batter" in source and ".dao" in source for source in maneuver_sources)
    if weapon == "gong_jian":
        assert any(".snipe" in source and ".gong_jian" in source for source in maneuver_sources)
        assert any(".barrage" in source and ".gong_jian" in source for source in maneuver_sources)


def inspect_action_sources(functions, maneuver_functions, info, maneuver_info, basic_functions=(), basic_info=None):
    """Both phases share their own snapshot; only compile outputs feed maneuvers."""
    seen, additions = {}, []
    # The compiler's own actions (typed data, weapons) are owners too: a plug-in duplicating one would make the compiler reject
    # the bundle with TYPED_ACTION_ID_COLLISION (factory_compiler), so the guard claims them first (Q1b review).
    claim_action_sources(info.get("actions") or [], "compiler", seen)
    for function in functions:
        # Direct calls keep assertions visible rather than swallowed by dispatch.
        rows = function(info) or []
        claim_action_sources(rows, function.__module__, seen)
        additions.extend(rows)
    if basic_info is not None:
        basic_info = {**basic_info, "actions": [*basic_info["actions"], *additions]}
        for function in basic_functions:
            rows = function(basic_info) or []
            claim_action_sources(rows, function.__module__, seen)
            additions.extend(rows)
    # The compiler extends its catalog with these additions right after its own pre-hook actions, before the basic
    # options it builds next (opportunity attack, Unarmed Strike, Grapple/Shove): keep that order here.
    captured, split = list(maneuver_info["actions"]), len(info.get("actions") or [])
    maneuver_info = {**maneuver_info, "actions": [*captured[:split], *additions, *captured[split:]]}
    for function in maneuver_functions:
        claim_action_sources((function(maneuver_info) or {}).get("actions") or [], function.__module__, seen)
    return seen


def claim_action_sources(rows, owner, seen):
    for row in rows:
        source = row.source_definition_id
        assert source not in seen, f"Action source {source!r} registered by {seen.get(source)} and {owner}; compile_actions and maneuvers must share unique ownership"
        seen[source] = owner


def test_action_source_guard_rejects_second_owner():
    from types import SimpleNamespace
    rows = [SimpleNamespace(source_definition_id="action:test.shared")]
    seen = {}
    claim_action_sources(rows, "combat.ext.first", seen)
    with pytest.raises(AssertionError, match="first.*second"):
        claim_action_sources(rows, "combat.ext.second", seen)


def test_no_feature_block_row_is_declared_in_two_rule_files():
    """combat/typed_reactions.py rules() merges combat/rules/feature_blocks.d/*.json in sorted filename order and lets a
    later file win, so a mechanic declared twice keeps only the later-sorting file's row and the earlier one's fields are
    discarded in silence. One mechanic, one file: extend the row where it already lives.

    AUTO14f1 found this by declaring tianxia.talent.hunger.marrow_furnace_pulse a second time under
    feature_blocks.d/hunger.json; the "reads" list that makes Marrow-Furnace Pulse's printed demon-beast half reachable was
    dropped without a word because riders_lane9.json sorts after hunger.json."""
    base = APP / "combat" / "rules" / "feature_blocks.json"
    owners: dict[str, str] = {}
    duplicates: list[str] = []
    for path in [base, *sorted((base.parent / "feature_blocks.d").glob("*.json"))]:
        for mechanic_id in (json.loads(path.read_text(encoding="utf-8")).get("features") or {}):
            if mechanic_id in owners and owners[mechanic_id] != path.name:
                duplicates.append(f"{mechanic_id}: {owners[mechanic_id]} and {path.name}")
            owners.setdefault(mechanic_id, path.name)
    assert not [row for row in duplicates if row.split(":")[0] not in FEATURE_BLOCK_DUPLICATE_DEBT], (
        "a feature-block row is silently replaced by filename order; extend the one that owns it",
        [row for row in duplicates if row.split(":")[0] not in FEATURE_BLOCK_DUPLICATE_DEBT])
    assert set(FEATURE_BLOCK_DUPLICATE_DEBT) - set(row.split(":")[0] for row in duplicates) == set(), \
        "a recorded duplicate was resolved; delete it from FEATURE_BLOCK_DUPLICATE_DEBT"


def test_action_source_guard_rejects_maneuver_collision():
    from types import SimpleNamespace
    row = SimpleNamespace(source_definition_id="action:test.batter")

    def compile_owner(info):
        assert info["actions"] == []
        return [row]

    def maneuver_owner(info):
        assert info["actions"] == [row], "Maneuvers must receive first-phase additions"
        return {"actions": [row]}

    with pytest.raises(AssertionError, match="Action source.*batter.*registered"):
        inspect_action_sources([compile_owner], [maneuver_owner], {"actions": []}, {"actions": []})


@pytest.mark.parametrize("source", [
    "from combat.gate4_engine import Gate4ControllerEngine as E\nE._transaction = lambda: None",
    "from combat import typed_executor as core\ncore.run_effects = lambda: None",
    "from combat import typed_executor as core\nother = core\nsetattr(other, 'run_effects', lambda: None)",
    "import types\ndef wrapper(): pass\ndef install(engine):\n engine._roll_save = types.MethodType(wrapper, engine)",
    "def install(engine):\n E = type(engine)\n E.changed = 1",
    "def wrapper(): pass\ndef install(engine):\n engine.__dict__['_roll_save'] = wrapper",
    "def wrapper(): pass\nreplacement = wrapper\ndef install(engine):\n engine._roll_save = replacement",
])
def test_patch_detector_rejects_aliases_and_instance_wrappers(source):
    assert patch_sites(ast.parse(source)), "Architecture detector missed a runtime core patch"


def test_private_detector_rejects_module_attribute_access():
    trees = {"other": ast.parse("def _secret(): pass")}
    assert private_sites(ast.parse("from . import other as shared\nshared._secret()"), trees)


def test_duplicate_effect_detector_sees_aliased_decorators():
    trees = {"a": ast.parse("from . import effect as register\n@register('same')\ndef first(): pass"),
             "b": ast.parse("from combat.ext import effect\n@effect('same')\ndef second(): pass")}
    assert len(registrations(trees)[("effect", "same")]) == 2


def test_core_id_detector_ignores_docs_but_flags_new_behavior():
    sites = core_id_sites(ast.parse('"TAL_DOCUMENTATION"\nx = "TAL_NEW_ABILITY"\ny = "NEW_BASE_PACKAGE"'))
    assert [value for value, _ in sites] == ["TAL_NEW_ABILITY", "NEW_BASE_PACKAGE"]


@pytest.mark.parametrize("bad", [{"data": {"delay": 0.5}}, {"data": {"object": object()}}])
def test_canonical_state_guard_rejects_float_and_object(bad):
    with pytest.raises(pytest.fail.Exception, match="JSON-canonical"):
        assert_canonical_saved_state(bad)


def test_action_source_guard_rejects_a_plugin_duplicating_a_compiler_action():
    from types import SimpleNamespace
    compiler_row = SimpleNamespace(source_definition_id="action:typed.x.compiled")
    duplicate = lambda info: [SimpleNamespace(source_definition_id="action:typed.x.compiled")]
    duplicate.__module__ = "combat.ext.dup"
    with pytest.raises(AssertionError, match="compiler.*combat.ext.dup"):
        inspect_action_sources([duplicate], [], {"actions": [compiler_row]}, {"actions": []})


def test_action_source_guard_rejects_a_maneuver_duplicating_a_compiler_action():
    from types import SimpleNamespace
    compiler_row = SimpleNamespace(source_definition_id="action:typed.x.compiled")
    maneuver = lambda info: {"actions": [SimpleNamespace(source_definition_id="action:typed.x.compiled")]}
    maneuver.__module__ = "combat.ext.dup_maneuver"
    with pytest.raises(AssertionError, match="compiler.*combat.ext.dup_maneuver"):
        inspect_action_sources([], [maneuver], {"actions": [compiler_row]}, {"actions": []})


# --- Rider text the fight log shows a player (MMX78) ------------------------
# Riders are read here through the same filter the log prints them with, so this guards what a player actually sees
# and not every bracketed authoring note the log already drops. The regexes live in tests/rider_text_support.py with
# test_auto19_thread.py, which reads the Snaring Crossing rider the same way.
def authority_riders():
    """(file, mechanic_id, rider index, rider text) for every authored rider."""

    for path in sorted((APP / "authority/typed_mechanics/reviewed_final.d").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for mechanic_id, record in (data.get("mechanics") or {}).items():
            for index, rider in enumerate(record.get("riders") or []):
                if isinstance(rider, str):
                    yield path.name, mechanic_id, index, rider


def printed_rules_text():
    """mechanic id -> the owner's exact printed rules text, the same map the fight log reads."""

    return json.loads((APP / "authority/typed_mechanics/rules_text.json").read_text(encoding="utf-8"))


def verbatim_printed_rule(printed, mechanic_id, rider):
    """True when this rider is the owner's own printed rule, not an authored engine note.

    An Insight the table cannot automate keeps its whole printed rules text as the one
    GM reminder, so a player reads the real sentence -- "move through one Formation
    boundary or spatial seam", "reveal a visible crack, weak point, pressure seam".
    Those are the owner's vocabulary, and paraphrasing or dropping them would delete a
    rule the fight still has to apply by hand. Only a rider that is character-for-character
    the printed text earns this; any note written by a reviewer or the builder is screened
    in full, and the structural checks (internal ids, code references) still run on both.
    """
    text = printed.get(mechanic_id)
    return isinstance(text, str) and text.strip() == rider.strip()


def test_printed_rider_text_never_shows_engine_notes():
    from combat.history_text import rider_text

    found = []
    for name, mechanic_id, index, rider in authority_riders():
        line = rider_text({"rider": rider}, "A Fighter", "Some Ability", "the target") or ""
        if problems := rider_problems(line):
            found.append(f"{name} {mechanic_id} rider {index}: {', '.join(problems)}\n    {line}")
    assert not found, (
        "Rider text reaches the fight log carrying internal ids or software talk. Rewrite the rider in "
        "reviewed_final.d as plain rules words naming what the GM must do, then rebuild with "
        "tools/build_typed_mechanics_authority.py:\n" + "\n".join(found))


def test_auto59_reviewed_riders_use_player_language_and_reach_generated_authority():
    """Pressure Points previews copy these notes verbatim; screen the authored text too."""
    reviewed = json.loads((APP / "authority/typed_mechanics/reviewed_final.d/auto59_pressure_points.json").read_text())
    generated = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    engineering_terms = re.compile(
        r"\b(?:engine|implementation|persisted|receipts?|filters?|allowances?|"
        r"source-qualified|target/purpose-qualified|shared next-save)\b", re.I)
    for mechanic_id, record in reviewed["mechanics"].items():
        assert record["riders"], f"Keep the remaining manual rules for {mechanic_id}"
        for rider in record["riders"]:
            assert not rider_problems(rider), (mechanic_id, rider)
            assert not engineering_terms.search(rider), (mechanic_id, rider)
        assert generated["mechanics"][mechanic_id]["riders"] == record["riders"]


def test_authored_rider_text_never_carries_an_internal_id():
    found = [f"{name} {mechanic_id} rider {index}: {rider}"
             for name, mechanic_id, index, rider in authority_riders() if RIDER_INTERNAL_ID.search(rider)]
    assert not found, (
        "Rider data names an internal id even where the log filters it. Name the thing in rules words:\n"
        + "\n".join(found))


def test_rider_detector_tells_rules_words_from_engine_words():
    for rules_text in ("Soul Hook restrains movement; it does not grant ownership of the soul.",
                       "You attach a small hook, weight, needle or spool to the Thread Line.",
                       "Chain of Condition: the other creature makes a Charisma saving throw.",
                       "While wielding a staff you may use it as a vault, brace, hook or pole."):
        assert not rider_problems(rules_text), f"Rules prose wrongly flagged: {rules_text}"
    assert rider_problems("Use narratively (blocked: no hook re-aims the technique).") == ["hook used as an engine term"]
    assert "engine word" in rider_problems("The reaction/passive compiler has no generic precondition hook.")
    assert rider_problems("Gate it on condition:typed.stance.demon_seed being present.") == ["internal id"]
    assert rider_problems("Applied by combat/ext/redirect_reactions.py instead.") == ["code reference"]
    assert not rider_problems("Spiritual Surgery is outside combat."), "a sentence that merely ends in 'combat.' is not a code reference"


def test_demon_seed_rider_reads_as_rules_not_as_engine_notes():
    """hunt87 finding 1: the printed reminder, from the built authority.

    A player fight log printed Demon Seed's reminder naming the internal id
    ``condition:typed.stance.demon_seed`` and reporting that "the reaction/passive
    compiler ... has no generic precondition-on-condition hook". The rider must
    tell the GM what to decide, and the decision must still be there: deleting the
    reminder would also make this pass, so the ruling is asserted as well.
    """

    from combat.history_text import rider_text

    authority = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
    riders = authority["mechanics"]["TAL_DAEMONIC_CULTIVATION_DEMON_SEED"]["riders"]
    line = " ".join(rider_text({"rider": rider}, "Tang Zhenfeng", "Demon Seed + Daemonic Augment: Bonus Damage", "the target") or ""
                    for rider in riders)
    assert not rider_problems(line), f"Demon Seed reminder is not player-readable: {line}"
    # Name the gated ability and the ruling. The review found the old assertion
    # passed on the first surviving sentence while the sentence carrying the
    # decision was dropped whole, because it named the GM.
    # Heaven-Spiting Recovery dropped out of this reminder on 2026-10-25: the engine
    # refuses it while Demon Seed is down (combat/ext/daemonic_riders.py row_allowed),
    # so only Borrow the Monster's Shape still needs the GM's call.
    assert "Borrow the Monster's Shape" in line, f"the gated ability is missing from the reminder: {line}"
    assert _source_phrase(" ".join(riders), 'treat it as unavailable', 'as a story choice') in line, (
        f"the GM decision was dropped instead of rewritten: {line}")
    ruling = next(rider for rider in riders if "Borrow the Monster's Shape" in rider)
    assert ruling in line, f"the GM decision was dropped instead of rewritten: {line}"
    assert "story choice" in line, f"the GM decision was dropped instead of rewritten: {line}"
    assert "gain 1 additional Corruption" in line, f"the printed Overdraw saving throw is gone: {line}"
    assert "condition:typed" not in line and "compiler" not in line.lower()


def test_built_authority_rider_text_never_shows_engine_notes():
    """The generated authority the fight engine reads, not just the authored rows.

    Reviewed rows are the editable source; this one is the build product, so a
    hand-edit or a stale rebuild that reintroduces an engine note fails here. The
    printed rules text legitimately says "Soul Hook" or "Chain of Condition", and
    those are parser-typed riders, so they are read through the same filter the
    fight log applies before the check.
    """

    from combat.history_text import rider_text

    authority = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
    printed = printed_rules_text()
    found = []
    for mechanic_id, record in (authority.get("mechanics") or {}).items():
        for index, rider in enumerate(record.get("riders") or []):
            if not isinstance(rider, str):
                continue
            own_words = verbatim_printed_rule(printed, mechanic_id, rider)
            line = rider_text({"rider": rider}, "A Fighter", "Some Ability", "the target") or ""
            problems = [problem for problem in rider_problems(line)
                        if not (own_words and problem == "engine word")]
            if problems:
                found.append(f"{mechanic_id} rider {index}: {', '.join(problems)}\n    {line}")
    assert not found, (
        "The built authority prints engine notes. Rebuild it with "
        "tools/build_typed_mechanics_authority.py after fixing reviewed_final.d:\n" + "\n".join(found))
    # Narrow by construction: only the vocabulary screen is skipped for the owner's own
    # sentence, and only that one check. A note the builder or a reviewer wrote is still
    # read in full, and an internal id or code reference still fails either way.


# The rider rows this lane rewrote to keep engine notes out of the fight log, with
# the rule each one must still deliver to a player. A vocabulary check cannot catch
# a rewrite that deletes the reminder: these assertions name the effect, and where
# the row states one, its trigger, cost and who it applies to, so losing any of
# those fails here instead of passing silently.
#
# Keep "the GM" out of the sentence that carries the rule. The fight log drops a
# whole sentence that names the GM (combat.history_text._TYPING_COMMENTARY), and a
# rule that needs a manual ruling must survive on its own; a dash note after the
# rule ("... by hand -- the GM's call") is the documented way to mark a ruling as
# manual, because the note is removed on its own.
REWRITTEN_MANUAL_RULES = [
    ("charge.json", "TAL_LIGHTNING_CHARGED_COUNTERMEASURE", 0, (
        "Failed Save, a reaction that uses no roll",
        "its damage reduction, AC bonus, shield value or movement prevention is reduced by your Proficiency Bonus",
        "It answers only a Charged or Conductive creature",
        "a visible qi circuit does not count")),
    # Sky-Fire Nerve Net's "you pick it yourself, the game never offers a second target" rider used to sit here.
    # It is gone because it is no longer true: combat/ext/lightning_riders.py now asks the owner for the additional
    # Charged creature and runs that creature's save, so the rule reaches the player as a real choice.
    ("ironroot.json", "TAL_DAEMONIC_CULTIVATION_DEMON_SEED", 1, (
        "Borrow the Monster's Shape needs Demon Seed to be active",
        "treat it as unavailable while Demon Seed is down, or allow it as a story choice")),
    ("life.json", "tianxia.talent.alchemy.pill_devouring", 0, (
        "declare what you are eating",
        "one ingredient worth at least 100 gp, or one pill you created")),
    ("life.json", "TAL_ALCHEMY_EXPLOSIVE_PILL", 0, (
        "choose Acid, Cold, Fire, Lightning or Poison when you refine the pill",
        "the damage types you prepared are offered there as well")),
    ("lock8_maximum_hp.json", "tianxia.subpath.qi.culinary_cultivator.feature.body_tempering_meal", 0, (
        "The game applies only the maximum Hit Points clause for you",
        "Every other choice about characteristics or Courses is granted by hand")),
    # The old Sacral Soul Gate / Afterimage Edge reminders were shadowed reviews,
    # not effective manual rules. Their unique owners are checked by rider freshness
    # below; the existing inner-soul-gate and echo-step combat tests cover automation.
    # AUTO52 2026-10-05 removed tianxia.talent.beauty.beauty_that_judges from this list: its printed judged wound is
    # engine-enforced now (combat/ext/charm_rules.py answers damage_dealt), so there is no manual sentence left to
    # keep reaching the log -- tests/test_auto52_beauty.py asserts the damage itself instead.
    ("riders_c8.json", "tianxia.tradition.spirit.well_of_hours.feature.ripple_of_before", 0, (
        "Time Debt: a tally you can carry, to a maximum of your Proficiency Bonus",
        "It cannot be passed to harmless creatures, disposable Assets or captives",
        "clearing them takes 10 quiet minutes")),
    ("riders_lane10.json", "TAL_FENCING_VACUUM_SLICE", 0, (
        "Vacuum Slice: one shared attack roll is made against both targets",
        "each target's effective Armor Class", "the usual reaction choices")),
    ("riders_lane3.json", "TAL_AXES_SPLITTING_STEP", 0, (
        "If Hewing Strike destroyed an unattended object, the step may be 10 feet instead",)),
    ("riders_lane3.json", "tianxia.talent.beauty.radiant_rivalry", 1, (
        "When a saving throw is made as a reaction, a Rivalry Mark is awarded or spent for it by hand",)),
    # A2FORMATIO automated single-target technique redirection; the ordinary
    # attack boundary remains manual and must still reach the player.
    ("riders_lane9.json", "tianxia.talent.formations.reflecting_gate", 0, (
        "If Reflecting Gate offers only Miss for an attack", "resolve redirection or rebound by hand",)),
("riders_lane9.json", "tianxia.talent.jester.too_proud_to_stop", 0, (
        "Use one compatible Punchline without spending your Reaction",)),
    ("shi.json", "foundation.karma_knot_root_v0_2B.ledger_witness", 0, (
        "Karmic Due is a pool you spend",
        "Spend 1 Karmic Due after rolling but before the outcome to add your Proficiency Bonus",
        "add the Proficiency Bonus to the roll you just made, in or out of combat")),
    ("subpaths.json", "tianxia.subpath.body.black_thorn_demon_body.feature.thorn_flesh_armory", 0, (
        "when you hit with an unarmed strike, you may spend 1 Demon Spine to add 2d6",
        "an unarmed strike the game resolves itself",
        "delayed damage equal to your Proficiency Bonus",
        "Movement does not add another 2d6 or apply fresh Bleeding",
        "the delayed damage does not stack: one reminder names each source's amount and damage type")),
    ("subpaths.json", "tianxia.subpath.qi.saber_wind_cultivator.feature.saber_gale_field", 0, (
        "Sweeping Delivery's \"spend 2 additional Qi and 1 Gale Momentum\"",
        "halved dice, no weapon damage, once per turn", "is worked out by hand")),
    ("sys_placed-effects.json", "TAL_TRAP_TRAPPED_SHIELD", 1, (
        "You must wield a shield",
        "When a melee attack misses you while you wield the shield",
        "choose whether to spend your Reaction to fire the Dart Mechanism at that attacker",
        "a melee attack the game does not resolve itself must be worked out by hand")),
    ("sys_resources-states.json", "TAL_KARMA_RECORD_THE_DEED", 0, (
        "Reaction, range 60 feet, once per round",
        "You Witness a Cause when you directly see or hear it",
        "the game asks you first, then places the Imprint and spends your Reaction")),
]

def _source_phrase(source, start, end):
    """Select the precise reminder clause from the reviewed source text."""
    first = source.index(start)
    return source[first:source.index(end, first) + len(end)]


def authored_rider(name, mechanic_id, index):
    data = json.loads((APP / "authority/typed_mechanics/reviewed_final.d" / name).read_text(encoding="utf-8"))
    return (data["mechanics"][mechanic_id].get("riders") or [])[index]


def _rider_sentence(rider, anchor):
    """The complete sentence of a rider row that names anchor.

    The reminder must keep the whole rule, so the expected text is read from the
    authored row at runtime instead of quoting printed prose in the test.
    """
    for sentence in re.split(r"(?<=\.)\s+", rider):
        if anchor in sentence:
            return sentence.strip()
    raise AssertionError(f"the rider row no longer says {anchor!r}: {rider}")


def test_rewritten_manual_rules_reach_the_player_log():
    """Every rewritten manual rule still prints, with its effect, trigger and cost.

    hunt87 rewrote 19 rider rows to keep engine notes out of the fight log, and the
    review found the rewrite itself cost players the rules: a sentence naming the
    GM is dropped whole, so "the GM takes your Proficiency Bonus off its damage
    reduction" printed nothing at all. These assertions read each row through the
    real composer and name the part a player needs, so the rule cannot go missing
    behind a passing vocabulary check.
    """
    from combat.history_text import rider_text

    found = []
    for name, mechanic_id, index, required in REWRITTEN_MANUAL_RULES:
        line = rider_text({"rider": authored_rider(name, mechanic_id, index)},
                          "Tang Zhenfeng", "Demon Seed", "the target")
        if not line:
            found.append(f"{name} {mechanic_id} rider {index}: prints nothing at all")
            continue
        missing = [part for part in required if part not in line]
        if missing:
            found.append(f"{name} {mechanic_id} rider {index}: lost {missing}\n    printed: {line}")
    assert not found, (
        "A manual rule no longer reaches the player. Keep the rule in the sentence and mark a manual "
        "ruling with a dash note after it -- a sentence that names the GM is dropped whole:\n"
        + "\n".join(found))


def test_rewritten_manual_rules_survive_in_the_built_authority():
    """The same rules, read from the generated authority the engine actually loads.

    Checklist item 11: the editable source is reviewed_final.d, so a stale or
    hand-edited build would keep shipping a rule the fight log no longer prints.
    """
    from combat.history_text import rider_text

    authority = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
    found = []
    for name, mechanic_id, index, required in REWRITTEN_MANUAL_RULES:
        riders = (authority["mechanics"].get(mechanic_id, {}).get("riders") or [])
        assert len(riders) > index, f"{mechanic_id} rider {index} is missing from the built authority"
        line = rider_text({"rider": riders[index]}, "Tang Zhenfeng", "Demon Seed", "the target")
        if not line:
            found.append(f"{mechanic_id} rider {index}: prints nothing at all")
            continue
        missing = [part for part in required if part not in line]
        if missing:
            found.append(f"{mechanic_id} rider {index}: lost {missing}\n    printed: {line}")
    assert not found, (
        "Rebuild the authority with tools/build_typed_mechanics_authority.py; the build product "
        "does not carry the rule the fight log has to print:\n" + "\n".join(found))


def _single_owner_rider_mismatches(authored, owner_of, before_overlay, authority, supplement):
    """Check source carry and final output separately across exact-input conversions."""
    from factory_authoring.rider_pattern_overlay import apply

    expected = copy.deepcopy(before_overlay)
    apply(expected, supplement)
    stale = []
    for mechanic_id, owners in owner_of.items():
        carried = before_overlay["mechanics"].get(mechanic_id, {}).get("riders") or []
        if carried != authored[mechanic_id]:
            stale.append(f"{owners[0]} {mechanic_id}: reviewed riders were not carried before conversion")
        built = authority["mechanics"].get(mechanic_id, {}).get("riders") or []
        final = expected["mechanics"].get(mechanic_id, {}).get("riders") or []
        if built != final:
            stale.append(f"{owners[0]} {mechanic_id}\n    expected: {final}\n    built:    {built}")
    return stale


@pytest.mark.parametrize("mutation", ["none", "stale_source", "stale_output", "unapproved_output"])
def test_rider_freshness_checks_both_sides_of_exact_input_conversion(mutation):
    from factory_authoring.rider_pattern_overlay import SCHEMA, coverage, digest

    original = {"source": {"text_sha256": "a" * 64}, "effects": [{"type": "damage", "flat": 1}],
                "riders": ["Once per turn.", "Declare the affected creature."], "coverage": "CORE_WITH_RIDERS"}
    converted = {**original, "riders": ["Declare the affected creature."]}
    converted["coverage"] = coverage(converted)
    row = {"text_sha256": "a" * 64, "input_sha256": digest(original), "output_sha256": digest(converted),
           "set": {"riders": converted["riders"]}, "remove": []}
    before = {"mechanics": {"synthetic": copy.deepcopy(original)}}
    actual = {"mechanics": {"synthetic": copy.deepcopy(converted)}}
    authored = {"synthetic": list(original["riders"])}
    if mutation == "stale_source":
        authored["synthetic"].append("A later owner review.")
    elif mutation == "stale_output":
        actual["mechanics"]["synthetic"] = copy.deepcopy(original)
    elif mutation == "unapproved_output":
        before["mechanics"]["synthetic"]["source"]["text_sha256"] = "b" * 64
    stale = _single_owner_rider_mismatches(authored, {"synthetic": ["synthetic.json"]}, before, actual,
                                          {"schema": SCHEMA, "mechanics": {"synthetic": row}})
    assert bool(stale) is (mutation != "none"), stale


def test_the_built_authority_carries_every_single_owner_rider_it_is_given():
    """No stale rebuild, for any sphere: a rider typed in one reviewed_final.d file must reach the build product.

    The editable source is ``reviewed_final.d``; ``authority/Tianxia_Typed_Mechanics_Authority_R1.json`` is what
    the fight engine and the log actually load. Editing a source rider and forgetting the builder leaves the table
    showing the sentence that was replaced -- which is how Alchemy's Pill Devouring reminder kept printing an
    ingredient cost with no value while its source read "at least 100 gp".

    Scope: every record with a ``riders`` list in reviewed_final.d. The builder rejects duplicate ownership,
    so no losing copies are skipped. Records that keep their riders as ``effects`` rows of type ``rider``
    are compared by the same source, not this list.

    General rider conversions deliberately remove reminders for automated effects. Check the reviewed
    list before that pass, then check the built list after its exact owner-text/input/output fingerprints
    admit the conversion. No converted ability is exempt from freshness checks.
    """
    owner_of: dict[str, list[str]] = defaultdict(list)
    authored: dict[str, list[str]] = {}
    for path in sorted((APP / "authority/typed_mechanics/reviewed_final.d").glob("*.json")):
        for mechanic_id, record in (json.loads(path.read_text(encoding="utf-8")).get("mechanics") or {}).items():
            if isinstance(record.get("riders"), list):
                owner_of[mechanic_id].append(path.name)
                authored.setdefault(mechanic_id, record["riders"])

    authority = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
    from tools.build_typed_mechanics_authority import build

    before_overlay = build(include_general_riders=False)
    supplement = json.loads((APP / "authority/typed_mechanics/general_rider_patterns.json").read_text())
    stale = _single_owner_rider_mismatches(authored, owner_of, before_overlay, authority, supplement)
    assert not stale, (
        "The built authority is older than its source. Rebuild it with "
        "tools/build_typed_mechanics_authority.py:\n" + "\n".join(sorted(stale)))


def test_trapped_shield_names_no_creature_category():
    """The trap's own row must match what the implementation watches.

    combat/ext/trap.py reacts to a typed attack_resolved event, checking melee
    range, the miss and a spare Reaction; it never looks at what kind of creature
    attacked. A row that promises "an attack made by a fighter" tells players their
    own shield works differently against a different creature, which is not true.
    """
    from combat.history_text import rider_text

    line = rider_text({"rider": authored_rider("sys_placed-effects.json", "TAL_TRAP_TRAPPED_SHIELD", 1)},
                      "Trap Handler", "Trapped Shield", "the attacker") or ""
    for word in ("fighter", "creature category", "typed", "legacy"):
        assert word not in line.lower(), (
            f"the reminder invents a category the implementation does not test for ({word!r}): {line}")
    assert "melee attack" in line and "misses you" in line, f"the printed trigger is gone: {line}"
    assert "Reaction" in line, f"the printed cost is gone: {line}"


@pytest.mark.parametrize("source", ("authored", "built"))
def test_thorn_flesh_armory_distinguishes_initial_hit_and_delayed_bleeding(source):
    """The displayed reminder separates the paid hit from the one delayed packet."""
    from combat.history_text import rider_text

    mechanic_id = "tianxia.subpath.body.black_thorn_demon_body.feature.thorn_flesh_armory"
    if source == "authored":
        rider = authored_rider("subpaths.json", mechanic_id, 0)
    else:
        authority = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
        rider = authority["mechanics"][mechanic_id]["riders"][0]
    line = rider_text({"rider": rider},
        "Black Thorn Adept", "Thorn-Flesh Armory", "the target") or ""
    assert _source_phrase(rider, 'Once per turn, when', 'damage to that hit') in line
    assert _source_phrase(rider, 'Constitution saving throw; on', 'of your next turn') in line
    assert "unarmed strike the game resolves itself" in line, f"the automated case is unnamed: {line}"
    assert _source_phrase(rider, 'While already Bleeding, the', 'Piercing or Slashing type') in line
    assert "Bleeding ends after that attack or movement commits" in line
    assert _source_phrase(rider, 'For movement or an', 'is applied by hand') in line
    assert _rider_sentence(rider, "Demon Spine to add 2d6") in line
    assert _rider_sentence(rider, "Constitution saving throw") in line
    assert _rider_sentence(rider, "first cumulative 10 feet") in line
    assert _rider_sentence(rider, "For movement or an attack") in line
    assert "Movement does not add another 2d6 or apply fresh Bleeding" in line
    assert "Forced movement and teleportation do not trigger this damage" in line
    assert "When the hit comes from movement" not in line


def test_reflecting_gate_retains_only_its_unautomated_attack_boundary():
    key = "tianxia.talent.formations.reflecting_gate"
    reviewed = json.loads((APP / "authority/typed_mechanics/reviewed_final.d/riders_lane9.json").read_text())["mechanics"][key]
    built = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"][key]
    assert reviewed["riders"] == built["riders"] == ["If Reflecting Gate offers only Miss for an attack, resolve redirection or rebound by hand."]
    assert built["coverage"] == "CORE_WITH_RIDERS"


def test_void_sealed_reaction_trigger_survives_scrambled_printed_prose():
    """The built seal retains Void’s trigger when public export rewrites prose."""
    from combat.reaction_triggers import classify_mechanic_all
    authority = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
    mechanic = copy.deepcopy(authority["mechanics"]["TAL_VOID_RETURN_THE_TECHNIQUE_TO_NOTHING"])
    activation = mechanic["activation"]
    assert "trigger_reading" not in activation  # Do not shadow the builder’s seal.
    assert activation["trigger_events"] == [{"kind": "technique_used", "range_ft": 120}]
    activation["trigger"] = "Zorvane plimbet quassidor under the vennish grault tole"
    matches = classify_mechanic_all(mechanic)
    assert len(matches) == 1 and matches[0].kind == "technique_used" and matches[0].runnable
    assert matches[0].range_ft == 120


def test_no_lane_reports_or_evidence_in_the_repository():
    """REPOFIX1 (Ino/Wang 2026-11-07): ~330 lane reports and evidence files were committed under fix/ and APP/fix/ (a
    brief's "fix/<label>.report.md" means /var/tmp/auto-audit/fix/, but a lane resolved it inside its worktree, where a
    tracked fix/ made the path look right). Breaks if a lane writes or commits either folder again; a filesystem check,
    so it also catches an uncommitted one and never skips in a copy without git."""
    for folder in (APP.parent / 'fix', APP / 'fix'):
        assert not folder.exists(), (f'{folder} exists: lane reports and evidence go in /var/tmp/auto-audit/fix/'
                                     '<label>.report.md / <label>-evidence/, never in the repo')
