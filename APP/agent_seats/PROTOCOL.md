# Factory AI player protocol: factory-seat/1

An AI controls one fighter through a saved MODEL seat. It chooses from the
fighter's current legal menu; the table checks every submitted step again.
It cannot run commands, change rules, inspect other fighters' private state, or
submit arbitrary engine actions. The built-in controller is a suggestion and
the fallback when a provider cannot answer.

## Connect any model

Set `FACTORY_SEAT_PROVIDERS` to an external JSON registry. Keep credentials in
the CLI account or an environment variable, never in the registry or fight.

* **CLI/OAuth:** `kind: "cli"`, `command: ["/absolute/path/to/adapter"]`.
  The adapter reads the entire prompt from stdin and prints only the final
  response on stdout (JSON for full/compact/tiny, a letter for choices).
  Configure the underlying CLI with tools disabled;
  discard its event stream, status messages and diagnostics. Authenticate before
  starting the game. The CLI transport has no vision or token-usage channel.
* **HTTP:** `kind: "openai_compatible"`, `base_url`, `model`, optional `key_env`.
  The transport posts to `<base_url>/chat/completions` with one user message
  containing the complete system instructions and decision frame, temperature
  0.2, and optional PNG content when `vision: true`. It reads
  `choices[0].message.content` and optional `usage` token counters. It supplies
  no tools. An API requiring a different wire format needs a compatible adapter.
* **Local:** `kind: "local"` uses that same HTTP contract, for example a local
  Ollama or llama.cpp compatible endpoint. The game never starts a model server.
* **Liquid d1:** `kind: "d1"`, `base_url` pointing at the loopback server or
  SSH tunnel. `model` is optional. This provider always uses text-only `choices`,
  including when a seat requests whole-turn planning. It rejects vision and chat
  `request_options`. The adapter posts `{state, options:{letter:description}}`
  to `<base_url>/decide`. State and criteria come exclusively from the same
  perception-filtered, budget-packed choices frame used by other small seats;
  shared effects/costs are included in each applicable criterion. The server
  asks one `action` question with `type:"choice"` and those criteria, then returns
  `{choice, confidence, probabilities, ms}`. An unoffered choice, malformed
  metrics, HTTP error or deadline uses the existing logged built-in fallback.
  No model server is started by the game. Start `tools/d1/d1_server.py` explicitly
  on the model host; use `tools/d1/fight_harness.py` for seeded stock comparisons.
  Successful decision logs add `decision` with the chosen letter,
  confidence, probabilities and server inference milliseconds. Existing
  `chosen`, `built_in_pick` and `latency_ms` retain their usual meanings.
  `decision_menu` records the offered criteria even when dispatch falls back.
  `tools/d1/providers.example.json` is an external-registry example; merge its
  row into an existing registry to preserve other configured providers.

Candidate option pools are expanded through the engine's typed choice domains;
the seat offers complete legal selections with readable mode names and selection
costs. Table commits pass those option ids through `TabletopService.act(option_ids=...)`,
a general service seam that validates the selection against the current candidate
and retains it through pending reactions. No ability rule or domain is inferred.
An intermediate follow-up menu without End turn asks for exactly one current
choice and then refreshes the fighter's view. It does not end the fighter's turn.

Each provider can set `timeout_s` (greater than 0, at most 180 for `local`,
at most 60 for HTTP remote and CLI; finite number, default 15) and
`max_plan_length` (integer 1–32; default 32). Two attempts share one deadline,
including prompt construction and optional image rendering. After each prompt
is built, the remaining allowance is recomputed; an expired decision dispatches
no provider call. Prompt construction is synchronous and cannot be preempted,
but it never grants extra provider waiting time. Start with 15 seconds and 8 plan steps;
measure before increasing either. Plan length 1 permits only End turn under
this version's complete-turn contract.

## Input

HTTP/local provider rows also accept `request_options`, merged into the request
body after defaults. The only allowed keys and values are:

| Key | Allowed values |
| --- | --- |
| `reasoning_budget` | Integer 0–32768; 0 disables thinking on servers that support it |
| `chat_template_kwargs` | Object containing only boolean `enable_thinking` |
| `temperature` | Finite number 0–2 (default 0.2) |
| `max_tokens` | Integer 1–32768; includes thinking tokens on some servers |
| `cache_prompt` | Boolean; defaults to true for `local`, omitted otherwise |

Unknown keys, nested template settings, secrets, strings in numeric settings,
and booleans in numeric settings are rejected. CLI providers reject this field.
Transport validates options again before sending; options cannot replace model,
messages, credentials, tools or streaming. Use only options your server supports:
llama.cpp versions/templates differ. For slow thinking models, try
`reasoning_budget: 0` or `chat_template_kwargs: {"enable_thinking": false}`;
a larger timeout alone does not remove thinking overhead. The README shows both
for a server supporting both. The game does not change server configuration.

For full/compact/tiny, the prompt is the system instruction text followed by a
newline and a compact JSON frame. Choices uses the short plain-text frame below.
The JSON frame includes:

| Field | Meaning |
| --- | --- |
| `protocol` | Exactly `factory-seat/1` |
| `decision_kind` | `TURN` or `REACTION` |
| `state` | Own resources and action availability, observed actors/objects and prior sight observations |
| `fighter`, `dao`, `schemas`, `format_examples`, `map_legend` | Stable fighter identity/temperament, both reply shapes, placeholder examples and map notation |
| `visible_map` | Observed terrain, walls, tree trunks and zones; no hidden map geometry |
| `legal_menu` | Available choices only; opaque stable keys, never candidate/version ids |
| `action_groups` | Shared action, description, cost and action-economy text; resolve the menu entry's `group` here |
| `built_in_pick`, `built_in_reason` | Advice from the built-in controller using the same own-view constraints |
| `reply_schema` | Strict JSON schema for this decision and provider's plan limit |
| `worked_example` | One valid example built from the current menu |
| `repair` | Present only after an invalid answer; explains how to correct it |

TURN entries retain `action`, `source`, `targets`, `destination`, and `options`.
Keys hash the action/source/targets/destination/options, so they remain stable
across refreshes when that choice is still present. Treat keys and source/actor
ids as opaque identifiers; use the names, prose and positions to understand them.
Groups collapse repeated prose without deleting destinations, targets or costs.

Coordinates are `(x,y)` squares of 5 feet. Terrain/zone/tree-trunk `cell_runs` contain
`[y,x_first,x_last]`, inclusive. Wall points are integer thousandths of a square.
`last_seen` gives past positions and rounds; it does not reveal a hidden
creature's current position or make it a legal target. The optional PNG uses the
same actor-only view. Only the acting fighter's private resources are included.

Dao summarizes temperament, preferred distance and resources to save. It grants
no abilities. Costs, action availability, targets, ranges and movement remain
subject to table legality. A later planned step may disappear after an earlier
step; the runner then requests a new plan with a fresh menu.

## Exact output

JSON-profile TURN requires `plan`; optional `why` is at most 160 characters:

```json
{"plan":["attack-key","end-key"],"why":"Attack the visible foe, then end my turn."}
```

Every element must be a current `legal_menu` key. Use 1 through
`max_plan_length` steps and finish with the End turn key. Keys may repeat when
the choice stays legal after execution; the runner never assumes it will.

REACTION requires all three decision fields; optional `why` has the same limit:

```json
{"selection":"USE","option_ids":["offered-option"],"spend":0,"why":"Protect the creature named in this trigger."}
```

```json
{"selection":"DECLINE","option_ids":[],"spend":0}
```

`option_ids` must be unique offered ids, within the choice's minimum/maximum.
`spend` must be an offered nonnegative integer, never a boolean or decimal.
DECLINE requires empty options and zero spend and is forbidden for mandatory
choices. The reaction menu names the ability, trigger, affected creature and
costs. Answer this trigger only; do not supply a turn plan.

## Small local models: choices

Set `"prompt_profile":"choices"` for a small local model that should only
choose a plan. The controller offers up to six distinct complete plans by default, ranked
by this fighter's built-in scoring, including a plan beginning with its
pick whenever complete mechanics fit alongside movement, and End turn here.
Ordinary menus aim for four to six options; long
complete plans may need two or three to fit the byte limit. Sparse
menus offer fewer rather than invent actions. With `max_plan_length:1`, one
active step fits. Each plan uses at most three active steps and respects smaller limits.
End is implicit in the prompt and does not count toward this limit; its key
remains the last internal runner step. Movement takes no Action. When movement
is legal, packing reserves a tactical move alongside the built-in pick and End.
Moves seek observed cover, close on visible enemies, retreat (with an opportunity
attack warning), watch a remembered approach, or search the perceived frontier.
No unseen enemy positions are consulted. Covered-position suggestions express
intent, not a guarantee about enemies outside the fighter's sight.
The controller pairs movement with a ranked action, or an Action with a ranked
Bonus Action, when those are currently offered. It does not predict dice rolls.
Each step is checked against the fresh menu; if it disappears, a new decision
is requested, just as with a JSON TURN plan.
If a plan began without any legal Move and an action grants movement, the
runner offers a fresh short list before the implicit End. This continuation
uses actual newly legal keys rather than predicting future destinations.
Choosing End turn here explicitly never triggers that continuation.
Moving into range or discovering a creature can likewise unlock an Action or
Bonus Action. Before the implicit End, the runner reoffers those newly legal
ability/target/mode choices from the fresh view. Mere new area-origin squares
and free preparation points do not trigger another decision.

Each option is one plain line naming the action/target or destination, a short
effect/cost summary and a reason derived from the controller's score components.
Only own-view creatures are used. The frame includes the fighter's name, HP,
one line of Dao and all observed threat/ally positions. It sends no full map,
opaque keys or other creatures' resources; tactical labels can refer to a
last-seen enemy position without asserting current occupancy. Turn plans retain every
step's complete supplied cost, including limited uses. Optional reasons and
whole alternatives yield first; HP/spatial facts and retained mechanics stay complete.
an oversized required plan falls back without dispatch. The table's costs and
rules remain authoritative. This intentionally trades
free-form planning and detail for short input/output.

Reply with one offered letter, **A–F** by default, up to **A–L** for larger menus.
`b`, `Option B` and `B) …` are accepted; prose
after punctuation must contain no other standalone letter (even an article).
Multiple letter mentions are rejected rather than interpreting the first one. Reactions
offer complete Use responses and Pass, except that mandatory choices cannot
offer Pass. The reaction frame names its ability, trigger and affected creature;
the supplied summary is shared once. Offered labels, descriptions and spend
amounts remain complete, including costs and durations. Alternatives are removed
before optional HP/spatial context; required facts are never truncated to fit.
At the minimum reaction menu, the fixed preamble and fighter/Dao flavor may also
yield to a letter-only instruction. The affected creature stays in the required
frame. Only exact repeated ability names and the exact repeated activation
sentence are factored out of the trigger; all other trigger prose remains.
This last-resort frame can change the cache prefix, including on a repair. One
invalid answer gets one repair retry within the same deadline; a second invalid
answer, oversized mandatory prompt, transport error or timeout uses built-in AI.

Choices is text-only and caps each initial/repair prompt at **800 UTF-8 bytes** by default,
a conservative content-token budget for byte-based tokenizers (server template
tokens are additional). HTTP/local requests set `max_tokens:5`, including when
request_options specified more. Disable thinking with supported request options;
CLI adapters must configure their own output limit. Stable instructions, fighter
name and Dao precede `Situation:` and are byte-identical across turns, reactions
and repairs for the same fighter/Dao. No local server is started.
Per-provider `choices_bytes` accepts integers 800–4800; `max_options` accepts
integers 3–12 (defaults 800 and 6). The registry validates both, and the final
dispatch boundary validates the byte ceiling again, including style overrides
and repairs. Recommended offline starting points: Qwen 9B 800/6, Haiku 5.5
2400/10, Luna and Sol 2400/12. These are menu-capacity choices, not measured
model-quality gains. Sparse or mechanically lengthy menus may offer fewer.

An optional provider `primer` (plain text, at most 1,200 characters, newlines
allowed) is injected exactly once per prompt. JSON profiles carry it as
`controller_guidance` in the fixed prefix. Text profiles carry it as one line,
"Guidance for this fighter's controller: ...", after the instructions and before
`Fighter:`; its newlines become spaces so it can never form an option line.
d1 plain endpoints prepend that line to `state`; the local AI app receives it in
`instructions`. Overlong or over-budget primers fail at registry load.

```json
{"primer": "Prefer doorways over open ground; keep Dao steady."}
```

### Paged next-step menus

Ranked menus and lengthy observations use a paged next-step frame rather than
complete-plan alternatives. B chooses the displayed action; A explicitly ends
the turn when available. I shows the next situation page, K shows the next rules
page for B, and L shows the next choices. Forward controls are offered only
while another page remains and never wrap to the beginning. At the final pages,
only action letters and J (back to earlier choices) remain. Browsing does not
execute or stage a step, spend an action, or remove legal choices. Selecting an
active step starts fresh pages to compose the next step of the plan.

## Small local models: compact

Set `"prompt_profile":"compact"` on the provider in `providers.json` or the
external registry. Omitted `prompt_profile` defaults to `"full"`, today's
complete own-view/menu frame. Both profiles use `factory-seat/1` and the same
strict JSON answers. No provider kind automatically opts into compact.

`"prompt_profile":"tiny"` uses the same selection/privacy rules with an
8,000-character ceiling rather than compact's unchanged 12,000-character ceiling.
It trims optional alternatives/map detail earlier. This targets roughly 1.5–3k
tokens, but characters are not tokenizer tokens; measure with your server.
Both profiles retain required choices and own resources or use the fallback.

Compact is text-only (even when `vision:true`) and caps each initial or repair
prompt at 12,000 characters, approximately 3,000 tokens depending on tokenizer.
It caps `max_plan_length` at 3 while respecting a smaller configured limit.
There is still exactly one repair retry within the original shared deadline.

The map starts as a 13-by-13-square window around the fighter, clipped to already
observed terrain, zones, trunks and wall pieces. Coordinates stay absolute;
`visible_map.window` is `[x_min,y_min,x_max,y_max]` inclusive. Blank map cells
may be unobserved. State retains the fighter's own resources/action availability,
up to twelve other known creatures within 60 feet, and every known creature
targeted by the selected actions (including distant ranged targets). Other
creatures' resources are excluded. Past sight memory is omitted. Dao becomes a
short temperament/distance/reserve line; it grants no rules or powers.

The menu retains the built-in pick and End turn, plus the highest-scored legal
groups from the built-in controller's public decision record: at most six groups,
twelve choices, and two variants per group. No unscored alternative is added.
Action descriptions, costs and economy are retained for offered choices, with
one tiny current-menu example. Answers are validated against this offered menu.
To fit the budget, the lowest-ranked optional alternatives are removed first,
then the map window shrinks to as little as 3-by-3 squares. Required choices and
own resources are never truncated. Repair-message overhead can cause further
optional trimming; use the menu in the current frame. An oversized mandatory frame falls back
without calling the provider. This is a deliberate information/choice tradeoff;
offline prompt/parse tests do not establish live model speed or combat strength.

The TURN schema is:

```json
{"type":"object","additionalProperties":false,"required":["plan"],"properties":{"plan":{"type":"array","minItems":1,"maxItems":32,"items":{"type":"string"}},"why":{"type":"string","maxLength":160}}}
```

`maxItems` uses the configured provider limit. The REACTION schema is:

```json
{"type":"object","additionalProperties":false,"required":["selection","option_ids","spend"],"properties":{"selection":{"enum":["USE","DECLINE"]},"option_ids":{"type":"array","uniqueItems":true,"items":{"type":"string"}},"spend":{"type":"integer","minimum":0},"why":{"type":"string","maxLength":160}}}
```

Schema validation alone is insufficient: the runner also validates current keys,
End turn, mandatory choices, offered option counts and spend amounts.

## Recovery and measurement

Full, compact and tiny put protocol instructions, canonical (sorted-key) fighter Dao,
both decision schemas, placeholder format examples and static map legend first.
Changing state, visible geometry, legal menu, suggestion, current-menu worked
example and repair error follow. The prefix is byte-identical for consecutive
turns, reactions and repairs with unchanged fighter Dao/profile/plan limit;
it contains no evolving positions, resources or round. Current-menu examples
remain dynamic because their legal keys can change. No hidden map content is
added to make a cache. `protocol.stable_prefix(prompt)` measures the leading
cacheable text; compare its UTF-8 byte length with the whole prompt for the
stable-prefix fraction. Actual cache hits depend on server support, tokenization
and whether another fighter evicts the prefix from a one-slot server.

For JSON profiles, one object surrounded by prose or code fences is accepted, as are trailing
commas outside strings. Duplicate JSON keys, multiple objects, arrays, unknown
fields, oversized replies and illegal decisions are rejected. The runner never
executes reply text or silently repairs an illegal key. It retries one invalid
answer using a bounded error message and the same observations (compact may trim
optional menu/map content further to fit). Transport errors or
timeouts fall back immediately; two invalid answers also fall back. A failed
turn uses built-in choices for the rest of that turn rather than waiting again.

Decision rows record protocol, attempts, invalid replies, cumulative prompt
characters, latency, known token counts, chosen plan and built-in pick. STEP
rows record executed candidates. Empty token counters mean unknown, not zero.
Every fallback also records `fallback_error`: the failing stage (`registry`,
`options`, `prompt`, `deadline`, `provider`, or `validation`), exception class,
and a single-line message bounded to 240 characters with the configured provider
credential redacted. Successful decisions record null. These diagnostics stay
in the local log; transport errors and raw replies are never sent as repairs.
Agreement compares the first selected step to the built-in suggestion; fallback
agreement must be reported separately from successful model agreement.

Compare providers on the same copied characters, arenas and seeds, with a
built-in mirror baseline. Report decision caps and unfinished fights; do not
count a capped fight as a loss. Use explicit call budgets for paid models and
include repair attempts in them. Fake-model tests establish protocol and fallback
behavior, not model intelligence. Real CLI/account and browser checks are opt-in;
the lead must run browser checks outside the sandbox with `/usr/bin/chromium`.
