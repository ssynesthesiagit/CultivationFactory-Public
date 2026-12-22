# Gentle Source Pulse

The existing Origin-Spirit Foundation stage compiler grants the printed Pulse.
Its one signed temporary-HP formula, range, Bonus Action and Dew payment remain
typed authority. `combat/ext/foundations3.py` seals its willing-recipient wrapper
and optional exact-instance cleanup. The public `willing_targets` transport asks
the recipient, including an enemy or neutral creature, on human and automatic turns. Pulse
opts into the shared provider's default-inert `allow_neutral_target` flag; unflagged
consumers keep their original enemy-only nonally variant. Lazy menu roots retain
their native expansion, and bound variants exclude allies so their original row
remains the sole ally/self option. Automatic
nonallies refuse; players decide. Origin-Spirit Vessel's separate optional bonus
uses its existing provider and once-per-round allowance.

## Private GM source input

The operator API `POST /api/combat/matches/{match_id}/world-facts` accepts
`{state_version, payload}`. This is the table-owner path; it is not a combat
option for a fighter or a way to supply consent. It rejects pending player
decisions, stale versions and terminal fights. The API follows the application's
existing trusted operator access model.

The generic `CombatService.world_fact` and `combat.fact_consent_admission`
contract are defined in this repository (`APP/combat/fact_consent_admission.py`).
Only this public contract and its recorded-input dispatch are used here; no
clinical consumers or authority records from any other branch were imported.
Gate3 and Gate4 changes dispatch/recover the generic versioned `WORLD_FACT_V1`
binding. There is no ability ID in those core files. The adapter additionally
exposes native modifier snapshots read-only. No schema subscriber means rejection.

For Pulse, payload fields are:

- `source`: `foundation.origin_spirit_body_v0_2B.gentle_source_pulse`
- `subject`: the affected creature's native actor ID
- `kind`: `gentle_pulse_minor_penalty`
- `scope`: `combat.fact_consent_admission.digest([match_id, source_definition_id, source_actor_id])`.
  The fight identity prevents a later encounter's coincident instance IDs from
  inheriting permission; the same saved fight keeps its permission through reload/replay.
- `expires_at`: whole combat-clock seconds, greater than the current clock and at
  most 86400 seconds later. This limits the declaration, not the original penalty.
- `readers`: explicit native creature IDs allowed to know this classification.
  Include the affected creature to let it choose relief; silence grants no access.
- `value`: a document with `condition_instances` and `modifier_instances` (lists
  of exact existing IDs, at least one total), their exact `source_definition_id`
  and `source_actor_id`, a plain `label`, `category`, `severity`, `excluded`, and
  integer `allow_pulse` (0 or 1).

Category is one of `hostile_drain`, `fear_pressure`, `curse_pressure`,
`spiritual_exhaustion`, or `backlash`. Severity is `minor` or `major`.
The GM supplies real source facts; the engine never infers these from teams,
action names or damage types. `excluded` must name every applicable printed
exclusion: `charmed`, `frightened`, `incapacitated`, `stunned`, `paralyzed`,
`possessed`, `exhaustion`, `major_curse`, `disease`, `hidden_injury`, `deviation`,
`realm_scale_affliction`. Known standard conditions and action-denying rules
cannot be relabeled to omit their exclusions. Unclassified benefits cannot be
annotated as mechanical penalties. Unknown compound native effects require the
GM's explicit classification; their source meaning is never guessed. The input creates no effect, changes no
source clock, grants no numeric benefit and cannot create or delete an instance.

The newest declaration for one subject/source pair replaces its prior
permission, including denial/revocation. The private receipt is journaled as a
native condition with serialized primitive data, hidden from condition pills.
Cold reload and mechanical replay reproduce the validated input. Keep receipts
and source classifications private; do not export owner fight data to public CI.

After Pulse grants temporary HP, the recipient may independently decline cleanup
or select exactly one remaining, authorized, minor, unexcluded instance. That
instance alone ends through the existing native condition/modifier-ending API.
Other instances, other sources, major conditions and source expiry remain intact.
The public `combat.penalty_instances.end_instance` helper also ends the exact
dependent components recorded by a native producer in `data.consequences`, but
only when source, owner and target all match. Major dependent conditions protect
the whole parent from Pulse cleanup. No broad condition-name deletion is used.
No classification or permission means ordinary temporary HP only. No additional
rule permitting removal of a major affliction is implemented by this record.

The record does not grant a rest recharge. Dew's native producer owns its cap,
once-per-round allowance and end-of-next-turn expiry; a new fight must not reset
the party's durable journey resource balance.
