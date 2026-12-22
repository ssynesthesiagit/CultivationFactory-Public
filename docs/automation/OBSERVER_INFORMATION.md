# Observer information

`combat.observer_information` is the public source-scoped information contract.
It is used by Bell-Tower revelation, directional marks, and Formation event
notifications. It can also serve any future source granting limited information.

- `publish(engine, viewer, source, owner, kind, details, expires) -> None`
  commits a private reading using native conditions. Actors must be the live
  native instances. `kind` is direction (a creature at half its maximum HP or
  less), mark_direction (a direction to a creature bearing the viewer's mark),
  resonance, concealment_exists, field_event, or declaration; details contain
  JSON primitives. The source and normal native expiry are required. This grants
  no sight or exact location. A kind and a direction are never two meanings of
  one word: the Blood-Moon mark reading publishes `mark_direction`, never
  `direction`.
- `readings(engine, viewer) -> list[dict]` returns only that observer's active
  readings, including rows from `observer_information_rows` providers. Native `senses.perception`
  includes nonempty readings in `information`. Stored readings are not automatically projected
  into perception: each source's `observer_information` provider must project its own readings to
  the viewer's `information`. Blood-Moon does this directly from the viewer's conditions.
  Callers must expose that projection to the corresponding seat.
- `sources(engine) -> list[dict]` collects real active condition and zone
  instances, their creator, CL, DC and exact authored classifications. Source
  authority uses the existing printed-category reader. Repeated-save ability
  can be recovered from actual committed SAVE_ROLLED receipts.
- Pure `observer_information_rows(engine, viewer) -> list[primitive dict] | None`
  supplies current limited information from a persisted grant. Missing providers
  and empty grants are inert and preserve existing payloads.
- `combat.information_results.describe` is the ONE place the player-facing
  wording is authored: an explicit clause per kind (plus the explicit `text` a
  provider supplies), prefixed with the ability that produced the fact. The
  table shows it through `fog_perception[viewer].information_text` and
  `observer_information[viewer].information_text`, rendered as textContent by
  `static/tabletop/information.js`; the browser never invents a sentence and
  there is no second information card.

`ext.information_sources` supplies the reviewed `information_source` effect and
`condition_state` profile opt-in. The effect has explicit `tags`, optional
`save_ability`, `full_control`, `permanent`, `authority` and native `duration`.
Its Source CL and save DC derive from the creating Context. Optional
`requires_declaration` uses actor-bound Needle confirmation with
`automatic=False`; no AI invents a subjective source fact. Refusal creates no
information source. Persisted native conditions retain the actual source actor,
source action, expiry and the declaration's authority actor across reload/replay.

No name, damage type, inactivity, team membership or narration establishes a
classification, willingness, death or anatomy. Consumers enforce their printed
range, plane, target and information limits. A direction never permits exact
position targeting and a concealment-exists failure never reveals its nature.

## Fixed environmental source intake

The native map-owner input `world_sources` is a list of at most 64 fixed
source profiles. `normalize_world_sources(rows, width, height)` validates and
copies them; absent input returns an empty list. `world_sources(engine)` reads
only the sealed battlefield snapshot. No actor declaration, inventory entry,
name or damage type grants a world source. Existing `sources(engine)` includes
these records for the same observer range/privacy policy as other sources.

Each record requires: distinct bounded `id`, plain `name`, `source_rule` text;
`shape` (sphere/cube/cylinder), whole-grid `x,y,z`, `size_ft`, `height_ft`;
`source_cl`, `save_dc`, `check_bonus`; explicit `removes` (smoke, dust and/or
airborne_particles); `targets` (mundane/cultivated/both); `duration_rounds`
(0 means fixed for the scene) and positive `cadence_rounds`. The source rule and
statistics come from the map author, using the existing native map save input.
They are not a creature's consent or declaration about somebody else's power.
The complete profile survives map normalization, battlefield sealing, cold
reload and mechanical replay. Expired profiles disappear from the pure view;
no actor, slot, Qi, Concentration or ability is created.

Dust Cloud consumes only explicit smoke/dust/particle removal that can affect
cultivated fields, wholly containing its actual remaining three-dimensional
volume. Much-lower ordinary authority cannot erase the field. Other eligible
sources make their native recorded check against the cloud's actual save DC
at their declared cadence. A check belongs to the fixed map source, never to
a nearby actor. Removal uses ordinary zone/concentration ending events.

This lane integrates the public module byte-for-byte from the owner-derived
commit `a9a81b72`, including the authority guard from `60e290f5` and
unknown-source correction from `22390ec7`. It does not import peer ability
implementations. Source producers remain with their owning plug-ins.

No name, damage type, inactivity, team membership or narration establishes a
classification, willingness, death or anatomy. Consumers enforce their printed
range, plane, target and information limits. A direction never permits exact
position targeting and a concealment-exists failure never reveals its nature.

Mercurial's `observer_information_rows` projects only the receiving creature's
learned activated-source damage types, Source CL and category. Its bookkeeping
conditions are omitted from the public condition/history projection. Quicksilver
Tell projects an expression to ordinary visible observers or in-range Qi Sensing;
an unlocated source's identity/position is never included. A positive, native
`information_profile.tags` entry `qi_concealment` is the source opt-in for hiding
that energy expression. Hidden/Invisible alone is not such an authority.
Material-thickness and exceptional sensing-through-barrier geometry require
the native scene profile; ordinary line-of-sight remains the conservative gate
where that geometry is unavailable. This limitation is not whole-row acceptance.
