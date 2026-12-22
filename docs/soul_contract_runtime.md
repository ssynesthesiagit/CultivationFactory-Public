# Soul-Collateral native runtime

The source provider is
`combat.ext.mgr_reserve_soul_collateral_contract_cultivator_sign_in_living_qi`.
It consumes the five earned source feature IDs at CL 3/6/10/14/18. The compiler
rejects simultaneous Oath-Ledger progression and replaces parsed approximations
with one source provider. Blueprint direct entry remains the native builder's
restricted Subpath selection; an actor cannot acquire this progression by
submitting an offer or declaration.

## Source-owned collection

All creature input uses the public fact/consent contract documented in
[fact_consent_admission.md](fact_consent_admission.md). The source is
`tianxia.subpath.qi.soul_collateral_contract_cultivator`. Each command enters
through `CombatService.journey_act`, with the journey's current revision and
actual actor ID. No private plug-in call is a command or acceptance path.

* `declare_fact`: publish an `offer` document at an arbitrary scope. Components
  are `grade`, `parties`, `consideration`, `terms`, `duration_seconds`,
  `completion`, `collateral`, `breach_trigger`, `foreclosure_right`,
  `release_conditions`, `acceptance`, `authorized_assignees`, `remote` (0/1),
  and `hidden_text_cl`. An optional `severe_breach_trigger` explicitly defines
  a Major severe breach. Sovereign offers additionally name `anchor` with a
  present `holder` and real `item_key`.
* `signature`: each party declares `{knowing:1,resisting:0,method:<unambiguous
  method>}` scoped to the canonical SHA256 of that exact offer. A later refusal
  supersedes the signature. Names or team membership never imply consent.
* `soul_contract_create`, `{offer_scope:<scope>}`: validate ownership, grade,
  parties, collateral, range and signatures, pay Qi, and advance the native
  journey clock by the entire ritual. A signature must remain live through
  completion. Pledging does not remove collateral.
* `binding_basis`: a party's explicit surrender/release/authority input for a
  non-Minor unwilling binding. It includes `basis`, `source_rule`, and
  `anti_contract` (0/1). `source_rule` describes the basis; it cannot establish
  mechanical subdual or protection. `completely_subdued` requires the native
  actor projection to show 0 HP, Dying/Stable, or a sourced helpless condition
  denying both actions and movement (such as Unconscious or Paralyzed). A
  travel-incapacitated toggle alone does not qualify. Explicit anti-contract
  authority is read through the existing typed condition-immunity contract for
  `soul_contract_binding`: source effects can produce it through ordinary
  immunity rows, modifiers, or a committed condition's
  `rule.condition_immunities`. The declared flag must match that native state;
  it never grants or removes protection. Both checks run on declaration and
  again when the ritual completes, so stale receipts cannot qualify a recovered
  target. A target 6+ CL lower automatically fails only while actually subdued
  and unprotected, regardless of the declared basis. Binding rolls,
  superior-CL checks and scene retry locks are native persisted events.
* `breach`: the party's own `{knowing:1,severity:<meaningful|severe>,term:<exact
  defined trigger>}` declaration scoped to the Contract ID.
  `soul_contract_breach`, `{contract_id:<id>}`, consumes that receipt once.
  Claims are capped per Contract, never pooled between obligations.
* `release`: each party declares 1 at its Contract ID; `soul_contract_release`
  requires every party's current acceptance. It clears unspent Claims and
  suppression, preserving previously consumed or transferred property.
* `soul_contract_record_property`, `{scope:<scope>}`: collect an existing world
  property recorded through the native **world-owner** endpoint. The `property`
  document names `kind`, `name`, `quantity`, `source_rule`, `source_cl`,
  `recognized`, `exceptional`, `pledge_permitted`, and `private_value`.
  Repeating a declaration cannot replenish the same property's native balance.
  An ordinary actor cannot declare that world-owner kind.

Collateral is a document keyed by party ID, containing exact pledge documents:
`kind`, `name`, `amount`, `resource` (a real resource/item/property identity),
`procedure`; optionally a mapped `destination`, actual `recipient`, or mapped
`territory`. Native carrying/resource state validates physical/property limits.
A memory procedure is `copy` or `seal`; other property transfer procedures are
`transfer`, `escrow`, or `consume`. Ordinary service adapters use native movement,
drop, delivery and door procedures. Campaign ordinary acts have their own native
receipt; they do not claim that an object or resource changed.

## Consumers and continuation

Combat entry imports paid source state into native ledger conditions and real
bound Anchor objects. Actions choose the exact Contract, breaching party,
pledge, beneficiary and legal route through native controller prompts. Claim
updates, damage, resources, custody, objects and private readings use ordinary
native events/reducers. Manual/Ask choices remain available on AI turns; an AI
cannot invent a knowing breach or another creature's assent.

Minor foreclosure supports Qi, both printed blood damage types, real item
freezing/relocation, movement, voice, ordinary service, and willing Claim
assignment. Assigned rights grant the foreclosure action, not the progression.
Major procedures create Anchors and offer native cultivation foreclosure,
calling and payment collection. Point collateral withholds only its finite
pledged current/maximum amount; suppression does not become destruction.
Sovereign breach records a creditor-owned pending penalty. Contract Court uses
a native fixed Anchor field and concentration. **Final Foreclosure is admitted
as printed: the Failed Save branch chooses one pledged result, and the Successful
Save branch suppresses one pledged system, removes 2 x PB current Cultivation
Points, and leaves one Claim unspent. The printed text sets no separate Claim
cost for the procedure, so none is charged.**

Generic source continuation uses `source_states`, `journey_initialize`,
`journey_snapshot_actor` and `journey_encounter_settled`. Source clocks resume
from remaining native time; retained Anchor damage and escrow are not repaired
by opening another encounter. `journey_end_scene` is an explicit table-owner
boundary, never inferred from waiting, resting, ending a fight, or reopening.
Qi Short Rest/full-session collection retains once-per-Long-Rest use and source
suppression; full sessions require actual calm ambient-Qi owner input.

Absent earned source features, admitted Contracts or source-owned conditions,
this provider creates no actions, conditions, objects, Claims, or resource
changes. There are no source-ID cases in core and no runtime patches.

## Native acceptance evidence and remaining gaps

The following checks are in `APP/tests/test_mgr_soul_contract_native.py`.
They describe the assertions present, not a completed run on any particular
tree. A green run of these checks alone does not establish whole-record
acceptance. Source IDs below share the prefix
`tianxia.subpath.qi.soul_collateral_contract_cultivator.feature.`.

* **CL3 — Sign in Living Qi** (`sign_in_living_qi`):
  `test_paid_minor_ritual_knowing_breach_native_foreclosure_reload_replay`,
  `test_admission_and_ritual_guards_are_atomic`, and
  `test_contract_breach_direction_reaches_native_perception` check paid creation,
  knowing assent/refusal, Claims, persisted enforcement and breach-direction
  delivery. Full Contract Sight analysis (all printed fields, range/plane and
  superior hidden-text authority) and every collateral admission limit remain
  unproven by native acceptance.
* **CL6 — Foreclose Minor Collateral** (`foreclose_minor_collateral`):
  the paid Minor test checks Qi collection;
  `test_minor_variants_native_expiry_and_replay` exercises Psychic blood damage,
  stopped movement, voice and a real dagger;
  `test_committed_contracts_write_only_reload_safe_journal_events` checks the
  item's saved journal. Necrotic damage, named-beneficiary variants, all item
  control/route/expiry cases, the movement pull, Service Foreclosure's ordinary
  actions/resisting save, and willing Claim Transfer remain unproven.
* **CL10 — Major Soul Covenant** (`major_soul_covenant`):
  `test_major_native_anchor_and_enforcement` checks the paid ritual, severe
  breach Claims and Anchor HP/AC/immunities;
  `test_major_surrender_native_save_and_scene_retry_guard` checks surrender,
  refusal of declared-only subdual/protection, native helplessness/ward
  continuation, automatic failure, receipt expiry and the scene retry lock.
  Other legal binding bases, superior-CL checks, all Major collateral profiles,
  meaningful-breach Claims, Anchor defenses and the attack/check/authority
  release paths remain unproven.
* **CL14 — Soul Foreclosure** (`soul_foreclosure`):
  `test_major_native_anchor_and_enforcement` exercises Call the Contracted
  Party, Qi-point suppression and Qi payment collection;
  `test_timed_contract_effect_keeps_its_duration_through_journey_settle` checks
  retained timed-effect duration. All remote/barrier and save/relative-CL
  branches, non-Qi system suppression (including Complete Cultivation
  Suppression), exact non-Qi payment profiles and reconstruction remain
  unproven.
* **CL18 — Sovereign Soul Contract** (`sovereign_soul_contract`):
  `test_sovereign_native_ritual_anchor_breach_penalty_and_court` checks the
  paid ritual, real Anchor statistics, PB Claims, one penalty and Court entry;
  `test_final_foreclosure_native_court_and_reload` checks the four-Claim/Court
  admission gate, Collect All Qi on failure, the successful-save outcome,
  once-per-Court use and explicit scene reset;
  `test_held_anchor_moves_with_its_holder_and_never_independently` checks
  committed Anchor custody. The other Sovereign penalties and failed-save
  Final Foreclosure results, all Sovereign/exceptional property profiles,
  Anchor resistance/repair/destruction/alteration, Court disclosure,
  concealment/range/Claim-discount/challenge behavior, other breaking routes
  and post-break reconstruction remain unproven.

Acquisition is no longer wholly untested:
`test_native_source_acquisition_guards_and_attainment` checks Direct Entry
and attainment, and
`test_native_conversion_spends_actual_sessions_and_replaces_only_attained_parent`
checks the default conversion procedure for one attained parent row. Conversion
of multiple attained rows and other authenticated source-specific procedures
remain unproven. These are acceptance-evidence gaps, not new GM riders or a
claim that an untested combat clause may be left unautomated.

## Native known secrets and communication

`declare_fact` kind `secret` records a creature's own private text. Then
`soul_contract_record_secret`, `{scope, name}`, collects an immutable native
known-secret identity and receipt. Voice collateral must refer to that actual
identity, not a decorative secret name. The collector does not infer knowledge
from a creature name, team, narration or damage type.

`communication_channel` is a world-owner-only document naming an actually
acquired method: `name`, `mode` (`writing`, `gesture`, `telepathy`, `other`),
`source_rule`, `range_ft`, and `source_cl`. `soul_contract_record_channel`,
`{scope}`, commits that native capability. An actor cannot grant itself a
telepathic or other method through an ordinary fact declaration. Existing
mechanically represented capabilities must retain their native acquisition;
world input is for otherwise unknown world-owner facts.

`soul_contract_share_secret`, `{scope, recipient, channel}`, is the journey
command. The table offers **Communicate a known secret**, with native choices
for the exact known secret, real method and eligible recipient. Speech consumes
native silence/hearing restrictions; other recorded methods consume their real
range. The actual recipient acquires the same native knowledge identity through
a committed condition, with no public text-content event. Voice Foreclosure
blocks its exact named secret through every method, while its speech/audible
restriction remains independent. Knowledge/method records continue through the
same source-state/encounter settlement path and remain hidden from shared
condition presentation. These new paths still require terminal acceptance.

## Native Direct and Conversion Entry

The native world owner records `source_access` with `{variant, route,
source_rule}` for this exact forbidden Variant. It records legal source access,
not earned features. The actual acquisition caller is
`CombatService.journey_acquire_source(..., source=<this parent>,
payload={access_scope})`. The source checks the real installed sheet's acquired
Qi Path, explicit current Path attainment, existing selection and earned parent
records. Direct Entry is the first Qi Subpath choice. Conversion requires the
Oath-Ledger parent and replaces only its actually attained matching rows,
including retiring parent actions/reactions/resources and recorded source
conditions. Another Qi progression is not retained in parallel.

Conversion preparation uses the same acquisition endpoint with
`{access_scope, procedure:"train", environment_scope}`. The creature first
records its own `conversion_environment` flag. Each successful preparation
advances two actual hours and records a Cultivation Session; full-session Qi
recovery remains once per Long Rest. Completion consumes one recorded session
per attained parent feature and makes a persisted native Cultivation Check
against `10 + PB + attained feature count`. Failure retains the parent and
consumes preparation. Success replaces all attained parent rows together. The
source access/training receipts are actual native inputs/events, not test
ownership flags. The default R17 procedure is implemented; a different printed
source procedure must have its own authenticated native producer.

The acquired sheet's source delta continues through `source_states` and is
merged with the actual current native sheet on reopening; unrelated later
sheet changes are preserved. New source milestones require actual increased
Path attainment or matching newly attained parent records. Reacquiring an
already owned Variant cannot reset Contracts, training, scene or resource uses.
