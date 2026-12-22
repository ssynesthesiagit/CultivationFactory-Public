# GM-Style Character Sheet Redesign Plan

Status: planned, not implemented
Owner decision: the Cultivation Factory becomes the unified player/GM application; the existing GM Screen is the visual and organizational reference for the Factory Character Sheet.

## Outcome

A completed Factory character must read like a real, usable character at first glance. Opening Character Sheets should immediately answer:

- Who is this character?
- What cultivation level, paths, method, foundation, Aspects, and talents do they have?
- What can they do in play?
- Are they complete and ready?
- Where are the less common technical/export details if they are needed?

The redesign uses the existing GM Screen Character Viewer as its information-hierarchy and visual-density reference. It does not copy the GM Screen application wholesale, duplicate mechanics, or introduce a second character-data authority.

## Product direction

The Factory is the long-term home for:

1. Character creation and saved character sheets.
2. Human-readable player and GM views.
3. Encounters, combat, NPC/GM controls, and hidden GM information.
4. Imports, backups, and portable character packages.

The old standalone GM Screen remains a reference and possible source of later features. Porting all GM tools is explicitly outside this layout stage.

## Reference implementation

GM Screen source:

`F:\DND\Maptools\Images\Xianxia\Cultivation Content\AIIO_P0_RUNTIME_DATA_R4\vendor\extracted\4daf167cf634f27efef4dd2f1c8700bb4b7037cc6234c32be1af90aea5916385\HF05ZVK_R1H_Phase2I_HF2\10_GM_SCREEN_TARGET\GM_Screen_HF05ZUI_R2K`

Key reference files:

- `index.html` — Character Viewer markup begins near the `fight` tab and `viewer-grid`.
- `styles.css` — dark workspace, compact panel, tab, summary, and responsive rules.
- `README.md` — reference behavior and package assumptions.

Reference server used during planning:

`http://127.0.0.1:8766/index.html`

If it is no longer running, serve the directory read-only with Python's standard HTTP server on port 8766. Use only the Codex in-app browser for rendered inspection.

Useful GM Screen design traits:

- Compact dashboard header and count/status pills.
- A small horizontal tab strip instead of one enormous continuous document.
- Clearly divided workspace regions with strong hierarchy.
- Dark, high-contrast character viewer with restrained gold/green accents.
- Human summaries first; raw packet and operational details later.
- Dense enough to use the available width without becoming a data dump.

## Current Factory checkpoint

Repository:

`F:\DND\Maptools\Images\Xianxia\Cultivation Content\REC1_P1CR5_EXECUTION_20260816\product\CultivationFactory-Public`

Application:

`F:\DND\Maptools\Images\Xianxia\Cultivation Content\REC1_P1CR5_EXECUTION_20260816\product\CultivationFactory-Public\APP`

Persistent data:

`F:\DND\Maptools\Images\Xianxia\Cultivation Content\REC1_P1CR5_EXECUTION_20260816\reports\final_browser\data`

Factory URL:

`http://127.0.0.1:8765/?verify=sheet-first&fix=browser-download-4`

Acceptance fixture already saved in Factory data:

- Final name: Scratch
- Project: `1fa3d364-e1d8-4850-9879-f325c95592df`
- Run: `cg1.run.fcd361d227ce4b9a967041eeca4d3f6b`
- CL 1
- State: `CLEAN_AND_FINALIZED`
- Revision: 17
- Blockers: 0
- Concept: An orphaned street urchin who learned to survive by trading secrets for scraps in the chaotic undercity.

Scratch was produced end to end by the detected local Qwen model. It is the primary fixture for proving that the new sheet exposes a real compiled character clearly.

Known presentation bug: the Character Sheets library card can display `AI-proposed character` instead of the finalized name `Scratch`. Correct final-name precedence is part of this stage.

## Scope boundaries

### In scope

- Character Sheets library/card readability.
- Final character-name precedence.
- Character Sheet visual hierarchy, navigation, spacing, density, and responsive behavior.
- Human-readable grouping and labels for data already returned by the Factory.
- Hiding AI/mechanical authority details, receipts, IDs, raw records, and export diagnostics under Advanced / Developer disclosures.
- Preserving all existing sheet buttons, exports, workflow status, and saved-character behavior.
- Small focused tests needed to protect name selection or renderer contracts.

### Out of scope

- Changing compilation, legality, acquisition, finalization, local-AI, API-provider, recovery, or persistence semantics.
- Rewriting the character schema or creating a second data model.
- Porting all GM Screen encounter/combat/GM features.
- Redesigning the character-creation wizard.
- Broad manual-chat polish.
- Broad test-suite cleanup.
- Deleting runtime evidence or cleaning the dirty worktree.

## Human-facing information architecture

### 1. Character library

Use a compact selector/library rather than a tall narrow rail that forces the sheet into unused space.

Each completed card shows:

- Final descriptive name.
- Cultivation level and realm if authoritative.
- Primary path or method summary.
- Ready/in-progress/needs-attention state in human language.

Working names, record IDs, run IDs, revision numbers, compile phase names, and receipt counts belong in Advanced / Developer.

On wider screens, use a compact top/left selector that yields most width to the active sheet. On narrower screens, collapse it above the sheet or into a dropdown/drawer. It must never leave a large blank right-hand region.

### 2. Character identity header

The dominant header contains:

- Final name and optional title.
- CL/realm.
- Short concept.
- Ready/attention badge.
- A compact character switcher when more than one character exists.

Keep this header visible or quickly recoverable while moving through sheet tabs.

### 3. At-a-glance summary

Use compact GM-style stat tiles for authoritative values that exist:

- Ability scores and modifiers.
- HP/defenses/derived combat values.
- Initiative, movement, reach, or other core play values.
- Resources that matter at the table.

Do not manufacture missing values. If a meaningful field is genuinely absent, use a concise `Not available yet` state and keep it visually secondary.

### 4. Sheet tabs

Use a compact horizontal tab/subnav inspired by the GM Screen. Recommended initial tabs:

1. Overview — identity, concept, CL/realm, readiness, core stats, concise build summary.
2. Combat — actions, reactions, attacks, defenses, movement, active resources.
3. Cultivation — paths, subpaths, method, foundation, Aspects, advancement state.
4. Abilities — learned talents/features organized by Aspect or source, with searchable/expandable descriptions.
5. Notes & Gear — equipment, descriptive notes, and other player-facing records when present.

Tabs may be omitted or merged when the payload lacks their data, but the renderer must remain deterministic. Overview always exists.

### 5. Abilities and talents

Show learned content first, not the entire rule catalog.

Each ability/talent card contains:

- Name.
- Owning aspect/source.
- Action type and cost where present.
- Range, duration, target/area, and resource usage where present.
- A short usable summary.
- Expandable full rules text.

Long text must wrap normally across a useful width. It must never create the one-word-per-line columns seen in the old Aspect layout.

### 6. Advancement and readiness

Keep the next legal advancement or unresolved human action visible but secondary to the playable sheet. A clean finalized character should say plainly that it is ready. If attention is required, show the blocker summary near the top and link/scroll directly to the exact resolution control.

### 7. Advanced / Developer

Closed by default. Place these here:

- Project/run/record IDs.
- Compile phase and revision diagnostics.
- Authority evidence and source manifests.
- Raw generated sheet JSON.
- Receipts, hashes, validation traces, and recovery metadata.
- Complete-request/response artifacts.
- Provider diagnostics.
- Low-frequency exports and compatibility actions.

Keep normal save/export language human. `Export Character Package` is the intended future-facing label; preserve current compatibility behavior even if a label changes.

## Visual system

Blend the GM Screen's organization with the Factory's established identity:

- Use the GM Screen's dark viewer surface for the active sheet, not for every Factory page.
- Retain Factory green as the primary interaction/status color.
- Use muted gold for section framing and cultivation emphasis.
- Use cream/light outer workspace only where it improves separation.
- Maintain strong contrast and readable body sizing.
- Prefer restrained borders, compact pills, and consistent panel spacing.
- Use the entire available content width; cap text line length inside panels rather than capping the whole workspace.
- Avoid nested borders that visually reproduce the current technical form layout.

The redesign should feel like one Factory application, not an iframe or a pasted second theme.

## Empty, loading, and error behavior

- No selection: show a centered, useful chooser—not an empty sheet.
- Loading: preserve the selected character and show skeleton/progress inside the intended panel geometry.
- Empty section: omit it or show one concise empty state; do not reserve a large blank column.
- Error: show a plain-language summary, a retry action when safe, and technical detail only under Advanced.
- Attention/blocker: show it near the identity header and provide a direct jump to the exact resolution surface.

## Existing implementation surface

Primary Factory files:

- `APP/static/index.html`
  - Character library layout starts near `character-library-layout` and `ownerCharacterSheet`.
  - Existing workflow/export panels must be preserved and reorganized, not removed.
- `APP/static/app.js`
  - `renderOwnerSheet(sheet)` is the primary renderer.
  - `renderOwnerProductionSheet(...)` and `renderOwnerExportAvailability(...)` are adjacent behavior surfaces.
  - Investigate final-name overlay from the existing character library/API before adding backend work.
- `APP/static/styles.css`
  - Existing `.character-library-layout`, `.owner-character-sheet`, `.owner-sheet-*`, `.sheet-*`, and responsive rules are the main CSS surface.

Avoid backend changes unless the finalized name or required human summary is provably absent from all current owner-sheet/character-list payloads. Prefer joining existing data client-side over changing persistence contracts.

## Implementation sequence

### Phase A — evidence and payload map

1. Read this plan, `CODEX_HANDOFF_CURRENT.md`, and the applicable `AGENTS.md`.
2. Capture the current Scratch Character Sheet in the Codex in-app browser.
3. Inspect the GM Screen Character Viewer reference and record the exact reusable layout patterns.
4. Map the live Scratch payload to the proposed sections; identify missing versus merely hidden data.
5. Confirm the source of the final character name and why the card currently falls back to `AI-proposed character`.

### Phase B — renderer and layout

1. Fix deterministic final-name precedence.
2. Refactor Character Sheets markup into the compact selector + dominant viewer shell.
3. Build identity header, overview tiles, tabs, and section containers.
4. Route learned talents/features into human-readable cards with expandable full text.
5. Move technical/AI/authority/export diagnostics into Advanced / Developer disclosures.
6. Preserve current buttons, IDs, event wiring, saved selection, and recovery behavior.

### Phase C — responsive and states

1. Remove unused right-side space at normal desktop widths.
2. Verify 100% and 125% display scaling.
3. Verify a narrow viewport without horizontal clipping or pathological text columns.
4. Verify no-selection, loading, completed, in-progress, and needs-attention states.

### Phase D — focused verification

1. Run syntax checks and only focused tests tied to name precedence/renderer contracts.
2. Perform one owning Codex in-app browser pass with Scratch.
3. Confirm all existing character actions and exports remain reachable.
4. Confirm the browser console is clean.
5. Run independent read-only review of the actual diff and rendered evidence.
6. Repair only concrete findings; do not start a general regression/polish campaign.

## Team routing for the implementation task

Follow the repository `AGENTS.md`:

- Root/Sol owns architecture, integration, final decisions, and final verification.
- Reuse the configured Browser Debugger for pre/post rendered evidence; it must use only the Codex in-app browser and must not modify application source.
- Reuse the configured Coder as the sole normal writer for `APP/static/app.js`, `APP/static/index.html`, `APP/static/styles.css`, and any focused tests.
- Reuse the configured Reviewer for independent read-only review.
- Do not spawn additional children and do not let children spawn children.
- Prove application-source bytes unchanged during read-only roles.

## Acceptance criteria

The stage is complete only when all of these are true:

1. Opening the completed fixture shows `Scratch` immediately in both the library and sheet header.
2. Within one normal desktop viewport, the user can see name, CL/realm, concept, path/method summary, main aspects/talents, and ready/attention state.
3. The active sheet uses the available width without a large empty right side.
4. Raw IDs, JSON, receipts, authority traces, and provider diagnostics are not visible by default.
5. Learned abilities are readable, grouped, and expandable; long descriptions do not collapse into narrow columns.
6. Existing selection, save, export, advancement, and resolution actions still work.
7. Refresh/recovery behavior remains explicit and does not silently move the user between steps.
8. Completed, in-progress, loading, empty, and needs-attention states are understandable without developer knowledge.
9. Layout is usable at 100%, 125%, and a narrow viewport.
10. Browser console has no new errors.
11. Focused tests and independent review pass.
12. No compilation, legality, finalization, recovery, or Local AI contract changed without a separately justified finding.

## Repository checkpoint policy

The private remote is the durable checkpoint. Preserve all authorized product work. Include source, migrations, focused tests, bundled fixed Lemonade runtime files, this plan, and the current handoff. Exclude generated `reports/`, `APP/_pytest_*`, source-hash scratch files, caches, logs, models, mutable Lemonade runtime state, and credentials.

Do not push this checkpoint to the public `origin` remote. Do not reset, clean, switch branches, or rewrite history.

## Fresh-task startup prompt

> Read `AGENTS.md`, `CODEX_HANDOFF_CURRENT.md`, and `CHARACTER_SHEET_GM_LAYOUT_PLAN.md` in the private CultivationFactory repository. Implement the planned GM-style Character Sheet redesign using the existing GM Screen Character Viewer only as the layout/information-hierarchy reference. The Factory remains the sole data/mechanics authority. Use the saved CLEAN_AND_FINALIZED Qwen character Scratch as the primary acceptance fixture, including fixing the library's `AI-proposed character` name fallback. Keep raw IDs/JSON/receipts/AI diagnostics under Advanced / Developer, preserve all existing actions and recovery behavior, and do not port the rest of the GM Screen in this stage. Follow the configured Browser Debugger → Coder → root in-app verification → Reviewer gates, reuse existing children only, run focused tests only, and use only the Codex in-app browser for rendered work—never Brave or Chrome.
