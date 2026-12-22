# Native fact and consent admission

`combat.fact_consent_admission.declare(session, actor_id, payload)` accepts the
native `CombatService.journey_act(..., actor_id, "declare_fact", payload)` path.
The payload has exactly `source`, `subject`, `kind`, `scope`, `value`,
`expires_at` (journey seconds), and `readers` (actor IDs). The caller must be the
subject's controller. A declaration is subjective input, never proof of a
mechanical event, creature type, damage provenance, acquisition or ownership.

A consumer registers `fact_admission_schema(session, source, subject, kind)` and
returns `value_type` (`text`, `flag`, `document`), `maximum_seconds`, and a plain
`description`. Exactly one schema must admit a declaration. Without one the
command rejects without mutation. The schema must gate its source's ownership.

`read(session, source, subject, kind, scope, viewer)` returns a copy of the most
recent unexpired record, only for the subject or an explicit reader. A later
refusal supersedes earlier consent. Records include actor authority, integer
clock, sequence, expiry and a SHA256 receipt. Values are bounded integer/string
documents. Events expose receipt IDs, not private values. The persisted journey
retains the immutable input history. Source-scoped scope hashes bind acceptance
to exact terms; changing terms needs new acceptance. Cold command replay uses
these records and the original native clock; no wall clock or network is used.

The journey API, like other journey commands, is a controller API. Its actor ID
must be bound by any remote caller to the authenticated controller; this module
does not invent GM authority from a submitted string. Each creature can supply
its own acceptance, resistance, surrender and knowingly-breached declarations.
World authority requires a separately authenticated native owner input source;
it must not be inferred from friendship, a name, narrative text or inactivity.

`admit_choice(ctx, subject, source, kind, scope, options, *, labels, prompt,
expires_on, readers=(), automatic_options=(), condition_labels=None)` collects one typed string choice
through the native table's controller transport, including off-turn human Ask
choices. It returns the immutable record or `None` on refusal. It spends no
Reaction. `condition_labels` maps an option value to the plain words its
condition pill shows (for example, which circumstance was recorded and that it
lasts until changed); an unmapped source keeps the generic label. It changes
text only, never the record. No automatic options means no AI declaration; consumers must supply
only options supported by that AI subject's information. The source consumer
must gate its ability before calling. `combat_records(engine, viewer, *,
source=None, kind=None, scope=None)` returns only that viewer's authorized active
records. Normal condition expiry and reducer replay own persistence. Generic
records are hidden from shared condition presentation. Each read checks its
SHA256 commitment; corrupt records fail closed.

An action that can ask another creature must seal
`typed.manual_inline_choice = true`, so the service probes that human controller
on AI turns as well. A caller must not use a creature's team as proof of
willingness, narration as mechanical source provenance, or a declaration to
replace a mechanically derivable native roll outcome.

`declare_world(session, payload)` is the separate trusted native world-owner
boundary. The public service caller is
`CombatService.journey_world_fact(journey_id, revision, payload)`, exposed by
`POST /api/combat/journeys/{journey_id}/world-facts`. A schema must explicitly
return `authority: "table_owner"`. Ordinary `declare_fact` rejects that kind;
world input rejects ordinary subject-consent kinds. The server supplies the
`table_owner` authority, never a submitted authority string. The same bounded
validation, privacy, expiry, immutable receipt and optimistic-revision checks
apply. Deployments with separate seats must bind this controller endpoint to
the authenticated GM/world owner, as with other native table-owner operations.
This path records world facts that cannot be derived from engine state; it does
not substitute for an available native acquisition, damage or roll event.

`CombatService.journey_end_scene(journey_id, revision, reason)`, exposed by
`POST /api/combat/journeys/{journey_id}/end-scene`, records a table-owner scene
boundary with an explicit reason. `journey_scene_end(session, previous, current)`
lets source consumers settle once-per-scene procedures. A rest or reopening a
journey never implies a scene boundary. No consumer means no source changes.

`visible_records(session, source, subject, kind, viewer)` enumerates the latest
source-qualified declarations for native menus through the same validated
`read` path. It preserves expiry, authority, receipt integrity and reader privacy;
superseded records never become visible again. Used by journey checks and
institutional activities.

The second production consumer is the native scene-owner operation itself:
`JourneyStore.end_scene` admits a one-second `system:journey.scene / scene_end`
world declaration scoped to the exact prior scene and revision, then records
its receipt on the actual `SCENE_ENDED` event. Declaring that fact alone cannot
change a scene, reset a source limit, or grant a feature. It works independently
of Soul Contracts and demonstrates distinct, actual world-owner semantics.
The Tea-Sage-named schema in the guard test is a test adapter, not a claim that
an unrelated printed Tea feature acquires new behavior.

## Source acquisition caller

`CombatService.journey_acquire_source(journey_id, revision, actor_id, source,
payload)` / `POST .../acquire-source` is a general native acquisition boundary.
The service reads the actual installed character; clients cannot submit a sheet
or earned IDs. Exactly one `journey_acquisition(session, actor_id, source,
payload, sheet)` provider must return `{sheet, acquisition_id}`. It validates its
source access, native preparation/costs, actual Path attainment, replacement and
progression. A `sheet: null` result can retain a paid failed attempt without a
new build. Otherwise the compiler publishes the acquired sheet, retaining held
amounts in its represented resource pools and retiring absent old pools. The
provider records the actual acquisition event and handles source-owned ending
and continuation. No provider means atomic rejection.

`journey_source_sheet(sheet, session, actor_id)` overlays only previously
committed source changes on the actual current installed sheet. The service
uses it for acquisition and journey reopening. It preserves unrelated later
native sheet changes. `journey_acquired(session, actor_id, source,
acquisition_id)` runs before the same native journey save. These contracts have
no ability-ID cases in core and do not make a declaration proof of an earned
feature: only successful native acquisition publishes that feature.
