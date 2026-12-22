# How the guided character build works

This is the plain-language account of what happens when you press **Build** on
the Local AI route. It describes the system as it runs on 2026-09-05, after the
first real Granite walks. Where the Factory's engine and the rulebooks disagree,
that is said out loud rather than smoothed over.

## 1. What you decide in the wizard

Everything you set before pressing Build is sealed into the request as owner
locks, and the walk treats those locks as binding:

- **Hard locks**: Paths, Subpaths, target CL, point-buy settings, items you
  locked. The walk pre-commits these; the model is never asked about them.
- **Planning preferences**: your ordered Aspect priorities and Talent
  priorities. These are *binding priorities*, not hints (owner decision 10).
  The walk deviates from them only when no legal option exists, and then it
  takes the closest legal thing.
- **Method planning mode**: AUTO defers the Method to the Factory's own
  planner unless you locked one.

An empty row in the sealed locks means "you did not decide this", never
"locked to nothing". That distinction cost us the first real build.

## 2. What the Factory grants at creation (and what it does not)

The Factory's engine builds the character by direct construction at the
requested CL. Per the rulebooks and the Factory's own catalog, a fresh
character receives:

| Grant | Source | Count |
|---|---|---|
| Background Aspect and its listed talent | Background | 1 + 1 |
| Free CL1 Aspect and one talent from it | AI-bootstrap free grant | 1 + 1 |
| Level talent from an Aspect the character already knows | every CL | 1 per CL |
| Ability Score Improvement or Cultivation Insight | CL 4, 8, 12, 16, 19 | 1 per milestone |
| Two Path skills per Path, one Origin skill, one Background language | Paths, Origin, Background | fixed |

The Factory does **not** generate trained choices at creation (the rulebook
allows up to three per CL, each of which can open a new Aspect). So every
Factory character has exactly two Aspects: the Background Aspect and the free
CL1 Aspect. This is the single biggest gap between the books and the engine
and it is an open owner decision, not something the walk can force.

Two smaller engine discrepancies are also open: the Factory grants CL 1 both
the free-Aspect talent and a level talent (the Core Rules say they are the
same talent), and the Background ability increase is modelled as one ability
plus an amount rather than "+2 to one or +1 to two of the listed three".

## 3. The walk, step by step

The controller does not ask the model for a whole plan. It walks a fixed list
of small steps. At each step it builds a menu of *only legal* options from the
sealed request, asks Granite to pick one option ID, and commits it. A menu
with a single legal option is committed without asking the model at all.

Order of steps:

1. **Path** picks (1 to 3), pre-committed if you locked them.
2. **Subpath** per Path, when the sealed request says one is required.
3. **Method**: only Methods whose attainment grants cover every selected Path.
   Deferral is legal once you have locked Paths.
4. **Foundation**: required at CL 5 and above; below CL 5 nothing is
   offered, because no character has a Foundation before the Foundation
   Realm. Method-Foundation compatibility filters the list only when a
   Method was actually committed; a deferred Method leaves every Foundation
   legal (before 2026-09-05 a deferred Method skipped the step entirely).
5. **Background**, **Background Aspect**, **Background Talent**, **Origin
   Insight**: all four mandatory. No "skip" is ever offered.
6. **Background ability** and **point buy**: exact typed presets.
7. **Free CL1 Aspect and talent**: the walk builds the complete legal pair set
   (about a thousand pairs across all Aspects), then narrows it to your
   priority Aspect that owns the most of your priority talents, then to your
   priority talents inside it. The server's own six-Aspect sample is used only
   when the sealed request carries no typed authority.
8. **Level talents**, one per CL in numeric order: only talents from Aspects
   the character actually knows, legal at that CL, with typed prerequisites
   satisfied. A legal owner-priority talent is always taken first.
9. **Aspect priorities** (planning list, grants nothing): your Aspect list
   first, then the free Aspect.
10. **Insight priorities**, **Insight occurrences** with their ability
    follow-up, **Ability Score Improvements**: from the sealed milestone
    contract; an Insight's prerequisites are checked against real
    acquisitions, and a non-repeatable Insight is never offered twice.
11. **Path progression**, CL 1 to target in numeric order: one Path advances
    per CL. The walk only offers Paths from which a legal final split is still
    reachable: every selected Path advances at least once, a Path with a
    locked Subpath or Tradition reaches that Subpath's minimum attainment
    (usually 3), and the governing Method's allocation rule holds (for
    example METHOD-083's "for every 2 AP to Body Refining, at least 1 AP to
    Spirit Awakening"). When only one Path can keep the split legal, it is
    committed without asking the model.
12. **Path skills**, **Origin skill**, **Background language**.
13. **Item priorities** (planning list; the rulebooks have no such concept).
14. **Identity**: name, title, and a one-sentence concept. Your own concept
    always wins if you wrote one.

If a step has no legal option and the validator requires it, the walk stops
with the step named, and **Resume Guided Build** continues from the saved step.

## 4. What "legal" means here

Legality is not the model's judgement. Each menu mirrors the exact predicate
the Factory's validator applies afterwards, so the model cannot pick anything
the validator would reject. The validator still runs on the assembled plan;
if it ever rejects a walk result, that is a defect in a menu, not a reason to
loosen the validator.

Two catalog stopgaps live in the walk until the catalog is corrected: records
named "... Stat Block" are never offered as talents (they are creature or
formation descriptions typed as talents in the catalog, with their real
prerequisite only in prose), and Method-Foundation compatibility lists are
honoured even though today's catalog publishes them empty.

Catalog release 2.9.4 / backgrounds 0.6.1 (2026-09-05) fixed two defects that
made most of the book unreachable: 526 talents whose typed prerequisite lacked
a kind were parked as "retained" and blocked from every build (Bone Bastion,
Deathless Guard), and 30 of 31 Backgrounds had no Aspect-and-talent package,
so only Abandoned Orphan could be locked. Both now publish. **Projects created
before the release keep their 2.9.3 rows and the old limits**; create a fresh
project to get the corrected catalog.

Three Backgrounds are still never presented: Artisan's Child, Imperial
Scholar, and Workshop Apprentice. Their tools line in the Background authority
("one artisan's tool of your choice") is a free tool choice the
starting-proficiency contract cannot model yet, and request assembly refuses
any presented Background without a complete contract entry. Stage 1 therefore
leaves them out and publishes the exclusion on the Background slot
(`starting_proficiency_exclusions`). Locking one of them in the wizard fails
with the usual "lock unavailable" error until the tool-choice contract exists
(backend plan, slice R5).

Origin Insights follow the same rule. The Origin grammar resolves "You gain
proficiency in A, B, or C" (with or without the Oxford comma, "chosen skill" or
"chosen option", or a single fixed skill) into a typed skill choice; 29 of the
50 Origins resolve. The other 21 offer a tool, kit, language, or trade as one of
the options and are not presented until the same tool-choice contract exists.
Grave Courtesy (Religion, History, or Medicine) is presented; before 2026-09-05
its Oxford comma made it unresolvable and a build that locked it failed at
validation.

## 5. Watching a build

The progress box updates every two seconds with the step position and the
catalogue names of everything committed so far. The "about 22 steps" estimate
is a placeholder; a CL10 build is closer to 55 steps. Request assembly, the
slow catalogue step before the walk begins, takes up to a minute.

## 6. Reading the review

- "Compiled result: N Aspects" counts Aspect *component cards* (base
  abilities such as Alchemy Check), not Aspects. The real Aspect count is in
  the compiled sheet's Aspect list.
- Talents are counted correctly: Background talent, free-pair talent, and one
  level talent per CL.
- A Way of Death listing may show records the character does not hold when an
  Insight connects to that Aspect. Those are dispositions, not grants.

## 7. Known open items

- Trained choices at creation (the two-Aspect problem). Needs an engine
  feature, not a walk change.
- CL 1 double talent and the Background ability increase shape (engine).
- Qi Cultivation key-ability choice (INT or CHA) is not a build step.
- Owner talent priorities that the sealed catalog does not offer at the target
  CL are silently unreachable; the review does not yet say which ones.
- Catalog defect: stat-block records typed as talents without typed
  prerequisites.
- A Method planned EXACT in the wizard that the sealed request cannot select
  now stops the build before Granite runs, with the reasons: not in the
  pinned compiler corpus (only METHOD-001 to 080 are), or access evidence
  required for its tier. METHOD-083 (Ancestor-Bone Lantern Covenant) is both.
  Set Method planning to AUTO to defer the Method, which is legal at creation,
  or pick an offered Method. Making the v0.6 Methods buildable is an owner
  decision recorded in the backend plan (G12).
- Review counts: "N Aspects" now counts real Aspects only; base abilities
  such as Grave Sense or Steal appear under their Aspect as automatic
  abilities, never as Aspects or talents. Stat blocks are not talents.
- Only the single-score +2 Background ability increase is modelled; the
  books also allow +1 to each of two (RAW-041).
- Projects created before catalog release 2.9.4 / 0.6.1 still carry the old
  locked rows (prerequisite-chained talents blocked, Abandoned Orphan the only
  buildable Background). Start a new project rather than migrating.
