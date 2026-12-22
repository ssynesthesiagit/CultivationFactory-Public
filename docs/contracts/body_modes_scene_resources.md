# Native Body scene and shared resources

Implementation: `combat/ext/body_modes_scene_resources.py`. Hook documentation:
the "Shared Body scene seam" block at the end of `combat/ext/__init__.py`.
Behaviour tests: `APP/tests/test_mgr_t14_body_scene_resources.py`.

This is the shared seam only: it owns scene identity, effective Body CL,
source availability, table-owner suppression facts and the paid-activation
receipt. Family providers (`body_mode_profiles` for Bojutsu and White Heron)
are separate slices; an unrelated compiled bundle has no profile, no events, no
conditions, no commands and no resource change.

## Public contracts

* `body_mode_profiles(bundle) -> list[dict] | None`: one entry per acquired Body
  scene source, each with a `source` and a player-facing `name`. The seam's own
  provider derives the default Body Refining profile from the compiled typed
  rows (`typed_passives`, `typed_reactions`, action sources); a family may
  declare its own narrower source instead. No answer means no scene.
* `scene_record(engine, actor, source)` returns that source's live
  `condition:typed.body_scene`, whose data is `source`, `scene_id`,
  `source_cl` and a non-player `label`. Records are evidence for consumers,
  never rendered text: `presentation_hidden_conditions` hides every record and
  suppression this module applies. A combatant that owns no profile never
  receives a record.
* `turn_key(engine)`: `match_seed:round:actor:TURN_STARTED sequence`, so extra
  and repeated slots stay distinct without a new persisted counter.
* `effective_body_cl(engine, actor)` starts from the compiled Body level
  (`body_mode_level`, itself capped by its owning Path profile and sheet CL by
  the `compile_bundle` hook) and folds
  `cultivation_effective_cl(engine, actor, path_id) -> int | None`.
  `available(engine, actor, feature, level)` also folds
  `cultivation_feature_available(engine, actor, feature) -> bool | None` and the
  live `condition:typed.cultivation_suppression` records. Missing answers retain
  compiled availability, so an unowned source changes nothing.
* `paid_activation_resolved(engine, actor, receipt) -> None`: strict completion
  notification derived from the native `RESOURCE_SPENT`/`RESOURCE_GAINED`
  events of the exact canonical source inside one transaction. Receipt fields:
  `source`, `paid` (>0 net Stamina), `payment_sequences`,
  `completion_sequence`, `turn`, `round`, `source_cl`. Each engine instance
  notifies once per paid transaction; the receipt grants and refunds nothing, so
  the original action or reaction stays the only payment authority.

## Suppression facts

`condition:typed.cultivation_suppression` carries the recorded fact's
`system`, its `feature_id` or `effective_cl` limit, `suppressed=1`, the
fact's `receipt_id`, `scope` and `kind`, plus its exact remaining scene time
as integer numerator/denominator. A suppression never erases anatomy, resources,
selection or spent scene allowances: only availability goes false, and only
until the recorded expiry.

Suppression is table-owner input, not creature consent:

1. `fact_admission_schema` answers `authority='table_owner'` only for a
   creature that actually owns a Body profile; `fact_admission_validate`
   requires the printed `source_rule`, its explicit `source_cl` and a complete
   scope.
2. `JourneyStore.admit(kind='body_suppression')` reaches it through the
   existing `journey_admission` hook, which declares through
   `fact_consent_admission.declare_world` and records `BODY_SOURCE_ADMITTED`
   with the GM reason. `CombatService.journey_admit` is the only entry point.
3. `journey_combat_bundle` exports `body_scene` (`scene_id`, the journey
   clock and each live suppression with its remaining rational time); the
   journey bundle is otherwise untouched, and `match_genesis` applies each fact
   as its own condition.
   `journey_snapshot_actor` removes those records from the encounter
   continuation snapshot, so a second encounter in the same journey re-derives
   them: the scene record carries the scene that is current then, and each live
   fact is applied once with its remaining time instead of inheriting a stale
   scene identity or an expiry counter measured from the earlier fight.
4. `turn_start` expires the condition on the committed round/slot clock. A
   rest, a rerolled Initiative, a reopened encounter or a caller-supplied
   boolean never ends a suppression or restores its allowance.

## Scene identity

`JourneyStore` persists `scene_id`/`scene_number` from creation.
`CombatService.journey_end_scene(journey_id, revision, reason)` is the only
renewal: it requires resumed travel and a nonempty reason, commits
`SCENE_ENDED` with service-derived `table_owner` authority, advances the
opaque identity and strictly notifies `journey_scene_end(session, previous,
next)`. The next encounter's scene record carries the new identity, so a rest
or an ordinary command cannot reopen a spent scene. Encounter time does not advance the journey clock. At encounter settlement,
remaining suppression time is committed as a successor world fact, so combat
consumption is not renewed in a later encounter; travel and rest continue to
advance the journey clock.

## Deliberately absent

`feature_levels`, `scene_resources`, per-source `set_record` replacement,
`resolution_numbers`, `journey_before_command`, the family providers and the
table-UI route for `journey_end_scene` belong to the later slices (Bojutsu,
White Heron, guard/attack timing), which are the first to hold a per-scene
allowance that a button must be able to reset. They are not part of this seam,
and no consumer in this slice selects a mode, spends a Mark or resets a scene
allowance.
