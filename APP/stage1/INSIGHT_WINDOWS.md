# Insight options for fresh requests

Stage 1 ranks eligible Insights by explicit preferences, Background-linked
Origins, lexical matches to the concept and locked choices, then a deterministic
hash shuffle. The seed is `character_creation.autogen_seed`, or the project ID
for an unseeded project. Ranking is advisory and never changes prerequisites.

Each window holds at most 30 rows. Its serialized choices also fit the byte budget
of the previous 50-row prefix. Required owner choices
repeat on each window; every other eligible row that fits appears on a subsequent
window. One row that is far too long for its share of the budget has its option
text shortened and a plain note saying so; only a row that cannot be shortened
enough is left out, and it never costs another row its place. An options-page
notice names those entries. Only name/description/display_name/summary may be
shortened; identifiers, source bindings, prerequisites and authority stay intact.

The whole window chain is frozen into the `insight_priorities` decision slot of a
fresh character-creation request, so an AI run chooses from every eligible row in
the chain rather than from one window. The slot is marked
`selection_semantics: "paged_insight_windows"`, which the request freezes as
`paged_selection_slots`. The acquisition authority contract remains alongside it.
The frozen page count is at least 6 and grows with the number of offered choices
(eleven choices plus a continuation button per page, with room for Skip).
The full chain may exceed the old 50-row prompt size: the per-window byte budget
does not discard later entries. Provider hard-cap repair is separate from this
selection contract. Nothing else changes: a
request frozen without the contract keeps the ordinary ceiling, and an ordinary
slot in a request that has the contract is unaffected.

Request other options before starting a run with
`POST /api/projects/{project_id}/stage1/prompt?insight_page=1` (zero-based).
An empty page returns `STAGE1_INSIGHT_PAGE_EMPTY` and `page_count`.
To start a run partway through the chain, append the owner lock
`stage1.insight_window_page` with the desired integer page before starting the
run through the existing project user-lock endpoint. Page selection does not grant
Insights.

Existing prompts and character-creation requests retain their recorded envelopes.
Retrieval, resume and `prepare_prompt` replay those exact bytes; only newly
generated prompts use this ranking. There is no data migration.
