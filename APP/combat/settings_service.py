"""Compact settings transport for table/sheet; no combat preview or sheet rebuild.

Gate3 owns durable batches. Character defaults are a separate validated preference
store, applied by the existing match_start hook only when creating a new fight.
"""
import json
import re
import threading

from .canonical import canonical_sha256
from .gate2_runtime_models import ActionDefinition, ActionIntent
from .gate3_storage import atomic_write_bytes


_PROJECT_LOCK = threading.RLock()

# Batch kinds are constants the functions above use as default arguments, so they
# are defined before the code that reads them (folded from combat/ext/setting_choices.py).
BATCH_KIND = "SETTINGS_BATCH_V1"
COMPOSITION_KIND = "OPTION_COMPOSITION_V1"
BATCH_KINDS = {BATCH_KIND, COMPOSITION_KIND}


def preset_path(table, project_id):
    # Reuse the existing project-ID validation; no caller-controlled paths.
    table.buttons._path(project_id)
    return table.combat.userdata_root / "tabletop_presets" / f"{project_id}.json"


def saved_presets(table, project_id):
    path = preset_path(table, project_id)
    return json.loads(path.read_text()) if path.is_file() else {}


def sheet_rows(table, project_id, bundle, affected_sources=None):
    """Attack-modifier rider rows; generic settings need no rider schema."""
    from .ext.attack_modifiers import project_rows
    actions = {a["source_definition_id"]: ActionDefinition.model_validate(a) for a in bundle["action_catalog"]}
    saved = [source for source in saved_presets(table, project_id).values()
             if source in actions and approved_key(actions[source]) is not None]
    return [row for row in project_rows(actions, bundle["actor_id"], saved, affected_sources)]


def batch_rows(engine, actor_id, sources):
    """Flatten affected modifier rows, keeping receipts schema-independent."""
    from .ext.attack_modifiers import batch_rows as modifier_rows
    return [row for row in modifier_rows(engine, actor_id, sources)]


def approved_key(action):
    from .ext.attack_modifiers import settings_batch_key
    key = settings_batch_key(action)
    return key if is_setting_action(action) and key is not None else None


def normalize(actions, actor_id, sources, kind=BATCH_KIND):
    if not isinstance(sources, list) or not 1 <= len(sources) <= 64:
        raise ValueError("Choose between one and 64 settings to save.")
    selected = {}
    for source in sources:
        action = actions.get(source)
        key = batch_key(action, kind) if action is not None and action.owner_id == actor_id else None
        if key is None:
            raise ValueError("That is not a preset this character owns.")
        selected[key] = source  # last absolute value wins
    return list(selected.values())


def changed_rows(actions, sources, kind=BATCH_KIND):
    return [{"key": list(batch_key(actions[source], kind)), "source": source,
             "button_id": f"act:{source}"} for source in sources]


def project_batch(table, project_id, sources):
    from .tabletop_service import _table_action_lock
    with _PROJECT_LOCK:
        path = preset_path(table, project_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Reuse the existing portable Windows/POSIX lock and bounded queue.
        # One preferences-directory lock prevents cross-process lost updates.
        with _table_action_lock(path.parent, project_id):
            _sheet, bundle, _summary = table._bundle_and_summary(project_id)
            actions = {a["source_definition_id"]: ActionDefinition.model_validate(a) for a in bundle["action_catalog"]}
            sources = normalize(actions, bundle["actor_id"], sources)
            saved = saved_presets(table, project_id)
            for source in sources:
                saved[json.dumps(approved_key(actions[source]))] = source
            atomic_write_bytes(path, json.dumps(saved, sort_keys=True).encode())
            return {"rows": changed_rows(actions, sources), "modifier_rows": sheet_rows(table, project_id, bundle, sources)}


def match_batch(table, match_id, actor_id, sources, request_id, *, kind=BATCH_KIND):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", request_id or ""):
        raise ValueError("A settings request needs a valid retry identifier.")
    # Cache only while all match inputs keep their existing service fingerprint.
    # The table lock covers validation through commit. Other writers invalidate
    # this cache, including ordinary attacks, metadata changes and journal recovery.
    cache = getattr(table, "_settings_sessions", {})
    def fingerprint_now():
        extra = []
        for path in (table.combat._metadata_path(match_id), table._pending_action_path(match_id),
                     table._match_dir(match_id) / "ControllerJournal.ndjson",
                     table._match_dir(match_id) / "Journal.ndjson"):
            extra.append((path.stat().st_size, path.stat().st_mtime_ns) if path.is_file() else None)
        return table.combat._fingerprint(match_id), tuple(extra)
    fingerprint = fingerprint_now()
    cached = cache.get(match_id)
    session = None
    if cached and cached[0] == fingerprint:
        try:
            # Reuse mechanical state only while the saved inputs are intact.
            # Current engine and policy source edits require no saved approval.
            table.combat.persistence._load_lock_genesis(cached[1].store)
        except Exception:
            cache.pop(match_id, None)
        else:
            session = cached[1]
    if session is None:
        session = table.combat._load_session(match_id)
    engine = session.engine
    sources = normalize(engine.action_catalog, actor_id, sources, kind)
    binding = {"kind": kind, "sources": sources}
    intent_id = f"settings:{actor_id}:{request_id}"
    # Retry identity is durable, not an in-memory receipt. Never replay a toggle
    # or reinterpret a request whose reply was lost after COMMIT.
    previous = next((r for r in session.mechanical._records if r["record_type"] == "PREPARE"
                     and r["intent"]["intent_id"] == intent_id), None)
    if previous:
        if previous["candidate_binding"] != binding:
            raise ValueError("That retry identifier was already used for different settings.")
        committed = any(r["record_type"] == "COMMIT" and r["transaction_id"] == previous["transaction_id"]
                        for r in session.mechanical._records)
        if committed:
            return {"rows": changed_rows(engine.action_catalog, sources, kind), "modifier_rows": batch_rows(engine, actor_id, sources),
                    "state_version": engine.state.state_version,
                    "last_sequence": engine.state.event_sequence, "request_id": request_id}
    if table._pending_action_path(match_id).is_file():
        raise ValueError("Answer the open combat question before saving these choices.")
    mode = getattr(engine, "typed_control_modes", {}).get(actor_id)
    if mode not in {"MANUAL", "SUGGESTED", "MANUAL_AI_BRIDGE"}:
        raise ValueError("Only a player-controlled character can save these choices.")
    intent = ActionIntent(intent_id=intent_id, decision_id="settings:v1", candidate_id=canonical_sha256(binding),
                          actor_id=actor_id, target_ids=(actor_id,), state_version=engine.state.state_version)
    # Validate before opening controller audit, too.
    table.combat.persistence._validate_intent_binding(engine, intent, binding)
    try:
        session.submit_intent(intent, primary_decision_record=None, reaction_provider=None, settings_binding=binding)
    except BaseException:
        cache.pop(match_id, None)
        raise
    cache[match_id] = (fingerprint_now(), session)
    while len(cache) > 8:
        cache.pop(next(iter(cache)))
    table._settings_sessions = cache
    return {"rows": changed_rows(engine.action_catalog, sources, kind), "modifier_rows": batch_rows(engine, actor_id, sources),
            "state_version": engine.state.state_version,
            "last_sequence": engine.state.event_sequence, "request_id": request_id}


def presets_for_roster(service, actor_ids):
    """Freeze project defaults in roster setup; old rosters have no new policy."""
    out = {}
    for actor_id in actor_ids:
        if not actor_id.startswith("actor:factory."):
            continue
        project = actor_id.removeprefix("actor:factory.")
        if not re.fullmatch(r"[0-9a-f-]{8,64}", project):
            continue
        path = service.userdata_root / "tabletop_presets" / f"{project}.json"
        if path.is_file():
            out[actor_id] = list(json.loads(path.read_text()).values())
    return out



from typing import Any



def install_ai_setting_defaults(engine: Any, actor: Any = None) -> None:
    """Install opt-in sealed choices for AI owners; used by match/turn-start hooks.

    Ability builders supply the condition, source and data. Existing choices,
    manual actors and unflagged historical bundles are left alone.
    """
    modes = getattr(engine, "typed_control_modes", None)
    if modes is None:
        modes = (getattr(engine, "_roster_setup", {}) or {}).get("participant_control_modes", {})
    for action in engine.action_catalog.values():
        default = (action.parameters or {}).get("ai_setting_default")
        if not default or not is_setting_action(action):
            continue
        owner = engine.state.actors.get(action.owner_id)
        if owner is None or (actor is not None and owner.entity_id != actor.entity_id):
            continue
        controller = owner.entity_id if owner.primary_combatant else owner.owner_id or owner.entity_id
        if (modes or {}).get(controller) not in {"LOCAL_AUTO", "API_AUTO"}:
            continue
        condition = default["condition_id"]
        if any(c.condition_id == condition for c in owner.conditions.values()):
            continue
        engine._apply_condition(owner, condition, default["source_definition_id"], owner.entity_id,
                                expires_on="UNTIL_REMOVED", data=dict(default["data"]))


def ai_setting_defaults_at_match_start(engine: Any) -> None:
    # Recorded sheet choices run first and take precedence over AI defaults.
    install_ai_setting_defaults(engine)


def ai_setting_defaults_at_turn_start(engine: Any, actor: Any) -> None:
    install_ai_setting_defaults(engine, actor)


def is_setting_action(action: Any) -> bool:
    """Whether a free self action only stores a selection or shows rules."""
    if action is None:
        return False
    get = action.get if isinstance(action, dict) else lambda key, default=None: getattr(action, key, default)
    if get("economy") != "NONE" or get("target_kind") != "SELF" or get("costs"):
        return False
    parameters = get("parameters") or {}
    return parameters.get("setting_only") is True


def composition_spec(action):
    """Explicit storage-only chooser contract, also used by the table client."""
    from .ext.attack_modifiers import composition
    if not is_setting_action(action):
        return None
    rows = [row for row in (composition(action), area_composition(action)) if row is not None]
    return rows[0] if len(rows) == 1 else None


def batch_key(action, kind=BATCH_KIND):
    if kind == COMPOSITION_KIND:
        spec = composition_spec(action)
        return tuple(spec["key"]) if spec else None
    from .ext.attack_modifiers import settings_batch_key as attack_batch_key

    keys = [key for key in (attack_batch_key(action),) if key is not None]
    return keys[0] if is_setting_action(action) and len(keys) == 1 else None


def area_composition(action):
    """Compiler-sealed area talents and augment toggles store choices only."""
    p = action.parameters or {}
    effects = (p.get("typed") or {}).get("effects") or []
    if len(effects) != 1:
        return None
    eff = effects[0]
    if (p.get("zone_shape") and eff.get("type") == "shape_zone"
            and eff.get("zone") == p["zone_shape"] and eff.get("talents") == p.get("shape_talents")):
        return {"key": ["shape", p["zone_shape"]], "mode": "select", "family": p.get("shape_of"),
                "costs": p.get("shape_costs") or {}}
    if (p.get("augment_toggle") and eff == {"type": "toggle_augment", "family": p["augment_toggle"], "augment": p.get("augment_key")}):
        return {"key": ["augment", p["augment_toggle"], p.get("augment_key")],
                "mode": "toggle" if p.get("augment_key") is not None else "clear", "family": p["augment_toggle"]}
    return None


def recorded_sheet_presets(engine):
    """Apply only newly recorded roster defaults, before AI defaults; reload replaces genesis."""
    from .typed_executor import Context, run_effects
    from .gate2_runtime_models import ActionIntent
    for actor_id, sources in (getattr(engine, "_roster_setup", {}) or {}).get("settings_presets_v1", {}).items():
        actor = engine.state.actors.get(actor_id)
        if actor is None:
            continue
        for source in sources:
            action = engine.action_catalog.get(source)
            if action is None or action.owner_id != actor_id or not is_setting_action(action):
                continue
            from .ext.attack_modifiers import settings_batch_key as attack_batch_key

            if len([key for key in (attack_batch_key(action),) if key is not None]) != 1:
                continue
            intent = ActionIntent(intent_id="system:sheet-presets", decision_id="settings:v1", candidate_id=source,
                                  state_version=engine.state.state_version, actor_id=actor_id)
            typed = action.parameters["typed"]
            run_effects(Context(engine, actor, action, intent, typed, [], None), typed["effects"])


def validate_batch(engine: Any, intent: Any, binding: dict) -> list[Any]:
    """Gate3/recovery seam: validate sealed, owned settings, never arbitrary free actions.

    The binding records the versioned opt-in policy and exact source definitions.
    Plug-ins explicitly approve their storage-only effects via settings_batch_key.
    Pending combat choices cannot be changed underneath an accepted preview.
    """
    from .canonical import canonical_sha256
    if set(binding) != {"kind", "sources"} or binding["kind"] not in BATCH_KINDS:
        raise ValueError("Invalid settings batch policy.")
    sources = binding["sources"]
    actor = engine.state.actors.get(intent.actor_id)
    if (not isinstance(sources, list) or not 1 <= len(sources) <= 64 or actor is None
            or engine.state.terminal_result is not None or engine.state.pending_resolution is not None
            or intent.state_version != engine.state.state_version
            or intent.candidate_id != canonical_sha256(binding)
            or intent.target_ids != (intent.actor_id,) or intent.option_ids or intent.destination is not None
            or intent.movement_path is not None or intent.relation_change is not None):
        raise ValueError("These choices cannot be saved in the current fight.")
    if (intent.reaction_decisions or intent.object_ids or intent.condition_instance_id is not None
            or intent.penalty_id is not None or intent.source_effect_dc is not None or intent.movement_mode is not None
            or intent.decision_id != "settings:v1"):
        raise ValueError("Settings cannot carry combat decisions.")
    actions, keys = [], set()
    for source in sources:
        action = engine.action_catalog.get(source) if isinstance(source, str) else None
        if action is None or action.owner_id != intent.actor_id or not is_setting_action(action):
            raise ValueError("That is not a setting this character owns.")
        key = batch_key(action, binding["kind"])
        if key is None or key in keys:
            raise ValueError("That setting does not support a batch, or was selected twice.")
        keys.add(key)
        actions.append(action)
    return actions


def execute_batch(engine: Any, intent: Any, binding: dict) -> None:
    """Execute the recorded storage-only policy with one version/event transaction.

    Used only by Gate3 after durable PREPARE, and by recovery/compatibility replay.
    No candidates, combat activation, economy, technique hooks or reaction preview.
    """
    from .typed_executor import Context, run_effects
    actions = validate_batch(engine, intent, binding)
    actor = engine.state.actors[intent.actor_id]
    with engine._transaction(actions[0].source_definition_id, intent.intent_id, actor.entity_id):
        for action in actions:
            typed = action.parameters["typed"]
            run_effects(Context(engine, actor, action, intent, typed, [], None), typed["effects"])


def setting_intent_event(engine: Any, event_type: str) -> bool:
    """INTENT_ACCEPTED for a selector is bookkeeping, not an action trigger."""
    return event_type == "INTENT_ACCEPTED" and bool(engine.events) and is_setting_action(
        engine.action_catalog.get(engine.events[-1].source_definition_id))
