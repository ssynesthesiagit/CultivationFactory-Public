# Asset and Anchor runtime contract

Public module: `combat.asset_anchor_runtime`. Default inert: only explicit calls
create state; old objects and saves retain their existing behavior.

* `create(engine, owner, source, profile, position, *, component, lifetime=None)`
  returns a validated `RuntimeObjectState`, committed through `OBJECT_UPDATED`.
  Profile: name, kind, ac, hp, source_cl, height_ft, group; optional threshold,
  immune, resist. An omitted immune or resist grants none: only the source's
  printed statistics may grant one. Component supplies printed structure geometry and semantics.
  It validates the whole occupied volume and connection to native terrain,
  authored roof support or an existing physical structure. A lifetime is the
  exact owning condition instance; the source owns ending it.
* `members(engine, owner_id=None, group=None, *, live=True)` returns persisted
  opted-in objects, scoped by owner/group; destroyed members require live=False.
* `stable(engine, position, *, ignore=())` queries committed terrain/support.
* `legal_placement(engine, cells, height_ft, *, ignore=(), require_support=True)`
  is pure and returns a boolean. It rejects creatures, solid objects, terrain,
  out-of-bounds volumes and unsupported creation. The source must additionally
  enforce its dimensions, endpoints, load, range, material, area and duration.
* `retire(engine, obj, source)` commits destruction, preserving past results.
* `repair_allowed(obj, source_cl, *, material=False)` rejects missing HP,
  specialist reconstruction, destroyed artifacts, absent reconstruction material,
  creator prohibitions and explicit absolute protections. It grants no control
  or authority contest success; the caller resolves any required contest.

Native source inputs are the owning action's selected placement, native map
support, and existing object IDs. No narration, damage name, ally relation or
inactivity supplies an authority fact. Private declarations must stay with their
source and intended observers. Consumers must keep human choices transactional,
record provenance and use the native reducer for cold reload and replay.

Mason creation uses this contract. Emergency Repairs independently consumes its
repair admission, including objects/vehicles/Anchors from other providers.

`component.air_passage=True` identifies an actual opening in an otherwise
physical structure. It is never inferred from names. Creation rejects a solid
addition that would close a creature's last native route to outside air.
`include_destroyed_objects=True` is an explicit action opt-in for nominated
broken targets; the source must still validate materials, lifetime and repair
permission. Native targeting preserves its ordinary range and sight checks.

`runtime_roof_surfaces(engine)` supplies the ordinary native roof schema from
live objects. `combat.runtime_surfaces.sync` preserves authored geometry and
rebuilds derived roofs after expiry, damage, movement and cold load.

`combat.journey_assets.JourneyAssetContext(session)` adapts committed scene
positions, footprints and objects to the same public placement/profile helper.
It journals complete object snapshots in the revision-checked native journey.
`grid_for(session, ignore=())` and `bind(session)` derive physical collision and
walkable surfaces without writing another geometry store. `journey_regions`
publishes exact source-owned travel routes. Absent runtime objects and source
providers, legacy journey behavior and serialization remain unchanged.

An Action mechanism opts in with `component.mechanism={name, open:0|1}` and a
compiled `asset_mechanisms` capability. Its public adjacent open/close actions
preserve native Action payment, object targeting and closing collision checks.
All movement, damage, repair, and lifetime policy remains source-owned.
