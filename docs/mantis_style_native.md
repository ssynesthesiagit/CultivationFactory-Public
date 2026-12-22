# Mantis Style native procedures

`combat/ext/mantis_style.py` owns Mantis Hooks, Joint Lock, Rapid Pincer,
Eye of the Mantis and Death of a Thousand Cuts. It extends their existing
provider and reviewed rows; it does not register another implementation.

## Source acquisition

`CombatService.journey_acquire_source(journey_id, revision, actor_id,
"tianxia.subpath.body.mantis_style", {"operation": "select"})` uses the
source owner's generic acquisition interface (53b92757a). The installed sheet
must be Body Refining CL3 or higher. Open School selection derives the CL3,
CL6, CL10, CL14 and CL18 milestones; callers cannot supply earned IDs. A
second Body Subpath is rejected. The source overlay, source CL and acquisition
receipt persist in `source_states` and native journey events. Compilation
preserves current resource balances. Reopening a journey reapplies its overlay.
No provider means acquisition is rejected with no save or grant.

## Combat paths

The existing `confirmed_hit_damage_dice` hook can mark the current resolver
specification `normal_damage_replaced=True` and set `fixed_damage`. This happens
before ordinary damage dice or hit bonus dice. Critical doubling cannot restore
the normal dice. Subsequent typed damage rows are suppressed unless they print
`applies_without_normal_damage=True`; non-damage hit triggers still execute.
Eligibility reads the current resolved attack specification, not a Mantis receipt
or an activation-wide flag. Registered hit bonuses use the same check before
spending their once-per-turn allowance; later ordinary strikes keep their riders.
Mantis Hooks uses this seam to choose ability-modifier-only damage. Native
physical Grapple records use `grapple_parts` and `hand_occupancy`, including the
maintaining hand, escape DC, Source CL, owner, reach and target-owned save choice.

Rapid Pincer replaces one selected unarmed strike within the Attack action.
It resolves each strike through the native attack executor and asks for each
legal target after the preceding strike. The additional strike carries the
existing `granted_attack` nonrecursion marker. Both strikes share the normal
per-turn limits for Hooks and Thousand Cuts. No extra Attack action is created.

Thousand Cuts uses `damage_packet_selection` on the confirmed hit. Its payment
and single rider are selected before its additional damage draw. Piercing
additional damage combines with a Piercing primary packet before defenses;
other primary types use the native mixed-component packet: type-specific defenses, one shared flat reduction/reaction stage, one HP commit and one Concentration save. Next-save
riders have dedicated qualification and consume only the next qualifying roll.
Dropping an object uses the public native held-possession/drop helpers and
rechecks the exact identity after the saving throw.

## Private diagnosis and explicit authority

Eye publishes through the named observer owner's `observer_information`
interface. `CombatService.observer_readings(match_id, viewer_id)` returns only
that viewer's readings; ordinary logs contain no profile values. Current native
HP, AC, defenses, Concentration, physical conditions and total physical save
modifiers determine the reading; only the listed fields are returned.

The named fact owner's GM input admits a source-scoped `diagnosis_concealment`
document through main's one journey seam:
`CombatService.journey_admit(journey_id, revision, subject, "diagnosis_concealment",
{"source", "scope", "value", "expires_at", "readers"}, gm=True, reason=...)`.
`fact_admission_schema` owns the document schema, `fact_admission_validate`
rejects an invalid document before any receipt exists, and the provider returns
`None` for every other kind so it cannot swallow another consumer's fact. Source is the Mantis parent; subject is the
concealed creature; value names `effect_source`, `source_cl`, `save_dc` and
`data` (a list of listed diagnostic field names). Optional `authority` is
`ordinary` or an explicitly GM-admitted `protected` source; known printed
protected authority is also derived through the shared observer reader. The GM records an actual
concealing effect; actor declarations cannot impersonate this authority.
Explicit readers and a bounded expiry are mandatory. Source acquisition
projects these replay-checked facts into native encounter authority, where an
equal-or-higher-CL concealment requires a Cultivation Check. Failure returns
`concealed` for those fields. Unrelated facts never grant concealment.

All persistent fields are JSON primitives and use native conditions, expiries,
commit/reload and replay. Without the acquired rows, an attributed Eye, or an
explicit admitted concealment, the extension adds no state or dice.

The journey menu also offers `mantis_eye` with exactly one target. It spends
3 actual Stamina and stores the private reading on its owner's source state.
Native `wait` and travel advance its exact elapsed-time expiry. Current native
bundles and encounter snapshots are read through the existing mechanical
readers; a temporary read projection cannot grant healing or resources. A live
Eye is carried into the next encounter with its remaining duration and existing
payment, rather than activating or charging again.

The existing native inventory producer retains explicit item restriction flags
through `carry.item_constraints`. This repairs the data path already read by
Scoundrel, Spirit commands and Mantis: an authored artifact flag survives
compilation and cold replay, so it cannot become an ordinary drop candidate.
Absent flags add no bundle fields; names do not classify artifacts or anatomy.

Combat-to-travel Eye continuation consumes Bell-Tower's public
`journey_snapshot_actor`/`journey_encounter_settled` contracts. Only this source's
Eye marks/readings are removed from the copied generic health snapshot. The
source export reads actual terminal marks and private snapshots, converts the
remaining round/initiative-slot clock to exact fractions of six seconds, and
retains that remaining duration on the journey clock. The terminal fight stays
immutable. Missing marks never resurrect an older travel mark or refund costs.

An Eye crossing from travel retains its exact remaining fractional seconds,
including on an immediate terminal export. Native combat observes time at its
round/initiative-slot boundaries; expiration uses the first such boundary at or
after the original deadline, rather than rounding remaining time to a full
round. The stored fractional deadline prevents that boundary quantization from
adding time on a return to travel.

The held-object menu queries public `can_drop_held_object` before offering an
item. The public drop operation rechecks that same exact held identity and its
existing item protections at commit, so a paid choice cannot be a known no-op.
Mantis additionally excludes worn items, body parts and integrated weapons.

Mantis validates its inline `document_schema` through main's strict
`fact_admission_validate` hook before committing input. Other sources retain
their own validation. The source schema checks exact diagnostic fields, typed
Source CL/DC, authority and unknown-key rejection. The Mason owner's public
`journey_combat_bundle` transform reads current fact receipts at entry; a GM
can admit concealment after school acquisition. Temporary travel diagnosis
uses the same transform. Admitted concealment also retains its exact fractional
deadline rather than rounding its remaining lifetime to a full round.

Admitted concealment is a real native timed condition. The continuation hooks
export only those attributed conditions whose admission appears in the sealed
bundle. Their original source/actor/authority receipt and actual remaining
clock persist in the family's ledger, including across journey reopening. An
expired effect is recorded as ended, so an older still-live declaration cannot
recreate it. A newer scope declaration supersedes it. GM input may include
`active: 0` with the same scope to record that the actual effect has ended;
actor declarations cannot supply this table-owner input. No continuation
creates a new admission or changes its original replay commitment.

Rapid Pincer also replaces a remaining unarmed strike in a mixed Attack action,
such as Grapple/Shove followed by strikes. It marks only the selected native
strike sequence and retains the underlying target-owned STR/DEX save. Each
continuation target query describes that strike, not the already-resolved
Grapple requirement. Drop-object saves use the feature's Cultivation DC even
when the surrounding ordinary Grapple has its different normal DC. Save modes
read the current save's native failure conditions, not another branch of the
compound action. Hooks uses the real ordinary Grapple option's reach, separate
from a longer strike/remote-hold range. Its light-hit declaration consumes one
activation even when the optional Grapple is declined or cannot be attempted;
the pending light benefit is bound to its actual committed attack roll.

A normal Attack action also offers Rapid Pincer at each actual eligible strike
boundary until used. Declining an earlier strike preserves the later choice.
The same sequence hook can append one strike to its native loop at that point,
so the two replacement strikes still resolve in order with ordinary packets.
The activation-local plan is bound to the actual loop Context, not another
sequence or a nested granted attack. The explicit preplanned variants remain
available. Source-specific enemy targeting on other techniques is preserved;
the all-creature correction applies to ordinary natural/unarmed options.

All three Mantis saves use the existing `save_dcs.save_dc(..., "cultivation")`
reader and native `basis: cultivation` resolution. The recorded technique DC
and an ordinary Grapple's Strength DC are distinct values; neither substitutes
for Cultivation Save DC. Hooks records that actual DC for its escape procedure.
A low-CON boundary test checks the real rolled save outcome rather than assuming
that a separately recorded high technique DC guarantees a failed Cultivation save.

The existing `maneuvers` compiler pass adds Pincer variants for native basic
Attack options created after `compile_actions`, including Grapple and Shove.
It skips bases that already have a Pincer variant. This preserves one family
provider and leaves catalogs without the acquired Pincer row unchanged.

Eye's normalized first-occurrence procedure qualifies its plural Grapple
benefit: the first attempt each native turn has Advantage (Disadvantage on
the target's save). The pure `attack_roll_modes` query reads its first-attack
receipt at native roll resolution (including reactions), without creating a
next-attack modifier; only `ATTACK_ROLLED` commits that receipt. Its `grapple_turn` receipt commits on the actual qualifying
save, independently of first attack and first Joint Lock. An ordinary Grapple
can consume it before a later Hooks Grapple, and a new turn restores it.

Private admitted diagnosis-concealment conditions stay out of shared condition
cards and history through the existing presentation hooks. History filtering
uses the recorded condition identity, so expiry cannot reveal an old private
ward. Actual conditions, source clocks and replay records remain unchanged;
Eye still publishes the allowed private diagnosis to its actual viewer.
