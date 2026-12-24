from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from .models import StrictModel
from .gate2_runtime_models import ActionIntent, MatchState, Position, TerminalResult

# Raise this number when a saved fight can no longer be read; older fights are then listed as such.
STORAGE_SCHEMA_VERSION = "TianxiaCombatMatchStorage.v2"
SNAPSHOT_SCHEMA = "TianxiaCombatSnapshot.v1"
MANIFEST_SCHEMA = "TianxiaCombatManifest.v1"
GENESIS_SCHEMA = "TianxiaCombatGenesis.v1"
MATCH_LOCK_SCHEMA = "TianxiaCombatMatchLock.v1"
RUNTIME_CONTROL_SCHEMA = "TianxiaGate3RuntimeControl.v1"


class Gate3ActorRuntimeControl(StrictModel):
    position: Position
    movement_remaining_ft: int = Field(ge=0)
    climbing: bool = Field(default=False, exclude_if=lambda value: not value)
    action_available: bool
    bonus_action_available: bool
    reaction_available: bool
    resources: dict[str, int]
    turn_flags: dict[str, Any]
    turns_started: int = Field(ge=0)
    # A summoned creature's record (combat/summons.py): commands lapse and creatures fall without an event of their own.
    summon: dict[str, Any] | None = Field(default=None, exclude_if=lambda value: value is None)


class Gate3ZoneRuntimeControl(StrictModel):
    active: bool
    per_turn_triggered: dict[str, int]


class Gate3RuntimeControl(StrictModel):
    schema_name: Literal["TianxiaGate3RuntimeControl.v1"] = Field(
        default=RUNTIME_CONTROL_SCHEMA, alias="schema"
    )
    round_number: int = Field(ge=1)
    current_slot_index: int = Field(ge=0)
    current_actor_id: str
    pending_resolution: dict[str, Any] | None
    actors: dict[str, Gate3ActorRuntimeControl]
    zones: dict[str, Gate3ZoneRuntimeControl]
    commanded_cui_this_turn: bool


class Gate3MatchLock(StrictModel):
    schema_name: Literal["TianxiaCombatMatchLock.v1"] = Field(
        default=MATCH_LOCK_SCHEMA, alias="schema"
    )
    match_id: str
    storage_schema_version: Literal["TianxiaCombatMatchStorage.v2"] = STORAGE_SCHEMA_VERSION
    match_seed: str
    initial_roll_counter: int = Field(ge=0)
    actor_ids: tuple[str, ...]
    created_at_display: str


class Gate3Genesis(StrictModel):
    schema_name: Literal["TianxiaCombatGenesis.v1"] = Field(
        default=GENESIS_SCHEMA, alias="schema"
    )
    match_id: str
    state: MatchState
    initial_events: tuple[dict[str, Any], ...]
    initial_rolls: tuple[dict[str, Any], ...]
    commanded_cui_this_turn: bool


class Gate3Snapshot(StrictModel):
    schema_name: Literal["TianxiaCombatSnapshot.v1"] = Field(
        default=SNAPSHOT_SCHEMA, alias="schema"
    )
    match_id: str
    journal_record_sequence: int = Field(ge=0)
    state: MatchState
    commanded_cui_this_turn: bool


class Gate3Manifest(StrictModel):
    schema_name: Literal["TianxiaCombatManifest.v1"] = Field(
        default=MANIFEST_SCHEMA, alias="schema"
    )
    match_id: str
    status: Literal["ACTIVE", "COMPLETE"]
    last_valid_journal_record: int = Field(ge=0)
    last_event_sequence: int = Field(ge=0)
    state_version: int = Field(ge=0)
    terminal_result: TerminalResult | None = None


class Gate3CommitPayload(StrictModel):
    transaction_id: str
    intent: ActionIntent
    post_state_version: int = Field(ge=0)
    event_sequence_start: int = Field(ge=0)
    event_sequence_end: int = Field(ge=0)
    roll_counter_start: int = Field(ge=0)
    roll_counter_end: int = Field(ge=0)
    events: tuple[dict[str, Any], ...]
    rolls: tuple[dict[str, Any], ...]
    terminal_result: TerminalResult | None = None
