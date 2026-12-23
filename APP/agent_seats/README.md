# Server model seats

`SeatRunner` controls fighters through `TabletopService.state`, `act`, and
`auto_step`, using the same candidate and decision/version checks as browser
buttons. It never patches the engine or changes a saved-fight lock file.
Fights without an explicit MODEL seat retain their existing controller paths.

## Providers

### Add a model in 2 minutes

1. Create an external registry, for example `/path/to/seat-providers.json`:
   `{"providers":[{"id":"my-model","kind":"cli","command":["/path/to/adapter"],"timeout_s":15,"max_plan_length":8}]}`.
2. Make the adapter read stdin and print the final JSON object on stdout;
   authenticate its CLI separately and disable tools. For HTTP/local models,
   use the existing examples below instead of an adapter.
3. Set `FACTORY_SEAT_PROVIDERS=/path/to/seat-providers.json` in the server's
   environment and assign the fighter a MODEL seat with provider `my-model`.
4. Check seat decisions for fallback/latency. Start with an isolated fight.

See [PROTOCOL.md](PROTOCOL.md) for the exact versioned input/output, worked
examples, own-view map format and one-retry recovery. No secrets belong in Git.

Edit `providers.json`, or set `FACTORY_SEAT_PROVIDERS` to an external registry.
The default registry is empty. There are no default accounts or network calls.
Provider ids are stable names used in fight files. Examples:

```json
{
  "providers": [
    {
      "id": "remote",
      "label": "My API model",
      "kind": "openai_compatible",
      "base_url": "https://api.example.com/v1",
      "model": "my-model",
      "key_env": "MY_MODEL_API_KEY",
      "timeout_s": 15,
      "vision": true
    },
    {
      "id": "local",
      "label": "Local llama.cpp",
      "kind": "local",
      "base_url": "http://127.0.0.1:8080/v1",
      "model": "local-model",
      "prompt_profile": "choices",
      "timeout_s": 120,
      "request_options": {
        "reasoning_budget": 0,
        "chat_template_kwargs": {"enable_thinking": false},
        "cache_prompt": true,
        "temperature": 0.2,
        "max_tokens": 5
      }
    },
    {
      "id": "oauth-cli",
      "label": "My signed-in CLI",
      "kind": "cli",
      "command": ["codex", "exec", "--ephemeral", "--sandbox", "read-only", "-"],
      "timeout_s": 30
    }
  ]
}
```

HTTP providers use the OpenAI-compatible `/chat/completions` contract; local
Ollama/llama.cpp endpoints must expose that contract too. `key_env` is a variable
NAME. Configure its value in the server environment, never in this file or a
fight. URLs with credentials/query parameters and unrecognized registry fields
are rejected. CLI commands are trusted owner configuration, executed as argv
without a shell; authenticate them outside the game, using their own account or
OAuth configuration. They read one prompt from stdin and print a JSON answer to
stdout. Disable tool execution using the CLI's own configuration. The example
CLI must be installed and signed in separately; no real CLI account was tested.
The CLI transport is text-only. Vision works for HTTP providers with `vision`.

**Small local models: choices.** Set `"prompt_profile":"choices"` to let the
controller build complete plans and ask the model for one letter. Options come
from this fighter's own built-in ranking and observed situation, including
End turn here and its pick when complete mechanics fit alongside movement.
Each step is checked again during execution. Reactions use
the same letter pattern, with Use responses and Pass when allowed. Prompts cap
at 800 UTF-8 bytes by default; HTTP/local answers cap at five tokens. Provider
settings `choices_bytes` (800–4800, default 800) and `max_options` (3–12,
default 6) allow larger menus, for example 2400 bytes and 12 options. More
space offers different destinations, targets and action combinations, without
padding duplicate plans. End turn here remains available. Movement takes no
Action; up to three active steps can include movement, Action and Bonus Action,
with End implicit. Tactical moves use only perceived geometry and last-seen
enemy locations. Each dispatched initial/repair frame uses that provider's hard
byte ceiling. One repair retry then
uses the built-in fallback. Stable fighter/Dao text comes first for cache reuse.
This profile limits planning/detail to reduce slow local prefill. See
[PROTOCOL.md](PROTOCOL.md) for sparse menus, mandatory reactions and budgets.

Optional owner primer: a provider row may set `primer` to plain text (at most
1,200 characters, no control characters except newlines). It is sent once in
every prompt profile, after fixed instructions and before the decision frame,
labelled "Guidance for this fighter's controller:". Rows without `primer` send
byte-identical prompts. Fight files and players never supply it. A primer that
would overflow its byte budget is refused when the registry loads; it is never truncated.
The `choices_bytes` budget always applies, because a model seat can switch any row to
"choices" style; the d1 app limit and the compact/tiny cap apply too. A primer uses up part of `choices_bytes`, so on a tight budget fewer alternatives fit in the menu; raise `choices_bytes` (or `max_options`) if a primer should not cost any options.
Example row:

```json
{"id": "local-qwen", "kind": "local", "model": "qwen", "base_url": "http://127.0.0.1:8080/v1",
 "prompt_profile": "choices", "choices_bytes": 2400,
 "primer": "Prefer doorways over open ground; keep Dao steady."}
```

When the runner offers a paged letter menu, B chooses the displayed action and
A ends the turn. I reads the next situation page, K the next rules page for B,
and L the next choices. Each forward control disappears at its last page; none
wraps to the beginning. J goes back to earlier choices without acting. Browsing
never spends an action or removes a legal choice. Selecting a step starts a
fresh menu for the next step of the plan.

**Compact JSON plans.** Set `"prompt_profile":"compact"` in the
provider row. The default is `"full"`. Compact sends at most 12,000 characters
per attempt: a cropped own-view map, nearby known creatures and selected targets,
a small menu ranked by built-in AI scores (always its pick and End turn), short
temperament, and one tiny example. Plans have at most three steps; one repair
retry shares the deadline. Compact disables images to avoid extra prefill work.
Required content that cannot fit falls back safely. See [PROTOCOL.md](PROTOCOL.md)
for selection/cropping limits. The game does not launch a local model server.

For slower local models, choose `"prompt_profile":"tiny"` (at most 8,000
characters per attempt) and disable thinking with supported `request_options`.
Only `reasoning_budget`, `chat_template_kwargs.enable_thinking`, `temperature`,
`max_tokens` and `cache_prompt` are accepted, with types/ranges in PROTOCOL.md.
Local requests default to `cache_prompt:true`; explicitly set false to opt out.
JSON profiles put stable instructions, schemas, format examples and fighter Dao
before changing observations/menu so a compatible server can reuse prefill.
Local timeouts can be up to 180 seconds; remote/CLI remain capped at 60.
Token counts and cache hits require live server measurement; neither a character
ceiling nor a bigger timeout guarantees a deadline. Built-in fallback remains.

## Endpoints and server driving

All routes use the app's existing session authorization for mutations.

| Endpoint | Result |
| --- | --- |
| `GET /api/tabletop/providers` | Provider ids, labels, kinds, model names, vision support; no credentials or commands |
| `POST /api/tabletop/matches/{id}/seat` | Body: `actor_id`, `control` (`MANUAL`, `AI`, `MODEL`), and `provider_id` for MODEL |
| `GET /api/tabletop/matches/{id}/seat-status` | Saved assignments plus `IDLE` or `DECIDING`, actor id, and “Fighter is deciding…” |
| `GET /api/tabletop/matches/{id}/seat-decisions?since=0&actor=…` | The last 30 decisions of the computer’s fighters, newest first: the built-in AI’s options, scores and reasons, a model’s plan, time and fallback |

MODEL uses the engine's existing MANUAL submission contract internally; AI maps
to LOCAL_AUTO. `Agent_Seats.json` lives inside the fight directory and survives
service restart. Only control and provider id are saved. Never remove this file
to change a seat: use the endpoint so the existing controller metadata agrees.

The table's documented `decision_driver` seam schedules work after table locks
are released. Setting a seat, reading a table state, or finishing an action wakes
one background runner per match. Four matches/transports can run concurrently;
each chunk performs at most 64 decisions and stops for a human prompt, a manual
turn, a paused fight, or completion. The next table refresh wakes another chunk.
After restart, opening the table resumes its saved seats. No persistent daemon
or startup-wide scan is installed.

Normal table reads never wait on a provider. Model-owned reaction prompts are
hidden from public responses and answered through the saved request, including
reactions during another fighter's turn. Human-owned prompts remain available.
Public Act/Auto Step requests cannot take over a model-owned decision. A human
can switch that fighter back to MANUAL using the seat endpoint.

## Decisions, privacy, and failures

The prompt is a compact actor view built from `senses.perception` for that fighter,
not a team-wide fog union. It contains known creatures, their displayed state,
the fighter's own resources, a legal menu, and the shipped built-in controller's
pick/reason evaluated against that perception and its normal AI candidate filter.
Hidden target candidates, hidden actor names in prose, other fighters' resources,
raw event feeds, and other viewers' perception are excluded. Reaction options
use opaque handles; the runner maps answers back to the engine's option ids.

Dao temperament comes from the existing controller policy and the fighter's own
installed sheet: Aspects, characteristic verbs, natural/testing/shadow meanings,
preferred distance, resource reserves, and stress posture. A saved-only/native
fighter without an installed sheet still gets its policy role/posture.

One model call proposes a whole remaining turn as a sequence of stable menu keys
ending in End turn. Each step resolves that description against a fresh menu;
candidate ids themselves never survive a decision. Reactions are separate calls.
If a planned step disappears, the runner asks for a new plan. A timeout, transport
error, malformed JSON, or illegal answer falls back to the built-in pick through
the same table legality checks. After a failed turn plan, built-in AI finishes
that turn without repeatedly waiting on the failed provider. Its next turn can
try the model again. A concurrent seat change discards the model reply; stale
decision bindings clear the plan and rebuild the menu.

Vision HTTP providers now receive a server-rendered 768 × 768 PNG on every model
turn or reaction call. Pillow is already used by the app; no browser is needed.
The grid uses the engine's zero-based `(x, y)` coordinates. Terrain, wall fragments
(including thin sight occluders), tree trunk squares, and zone cells are clipped to this fighter's
visible cells. Known creatures show names, teams, HP bars, and a gold ring for
the fighter. Grey X markers are previously observed squares, never hidden current
positions or HP. `Agent_Sight.json` stores those observations separately from the
sealed engine state; a reload retains them. Unobserved creatures have no marker.
Sight-memory read/update/atomic replacement uses the table's shared per-match
thread lock followed by its cross-process action lock, in the same order as table
writes. Independent runners retain each observer's updates. Rendering and
provider calls run after these locks release.
Observation starts when the runner first builds that fighter's view; it does not
reconstruct past sight from the event log.
Circles use the table map's center and radius-point convention. Trees show only
visible trunk squares (one square or a two-by-two trunk), labelled as blocking
movement and sight; no unseen canopy or trunk extent is disclosed.

`render_png(view) -> bytes` can still be injected. It receives only
the redacted actor view; it has no engine/map/session access. The default renderer
keeps at most 16 PNGs in memory, keyed by the full view including match, fighter,
and state version. Text-only providers never invoke it. Renderer/provider work
shares the strict caller deadline (maximum 180 seconds for local providers,
60 seconds otherwise). Timed-out HTTP or injected
providers may remain in a bounded daemon thread until their own I/O ends; at most
four transports can be outstanding. CLI subprocesses receive their own timeout.
Late answers never commit. No raw prompts, replies, stderr, URLs, or exception
messages are logged. Decision history is `Agent_Decisions.jsonl` in the fight;
recent history reads are capped to a 64 KiB tail.

Older pending reactions without the new context field are regenerated by the
public noncommitting preview, using the saved provider intent or deterministic
built-in pick for automatic turns. The preview must reproduce the exact saved
checkpoint before the runner answers it. The general `controller_preview` seam
also supports future server-side comparisons of controller proposals; it grants
no commit authority and leaves the browser's default preview checks unchanged.

## Verification

Model-seat fights keep observing human menus: a model reaction can suspend a
human action, then expose a human prompt without any committed event. The public
state marks hidden model reactions with `model_deciding`; the table resumes each
visible pending prompt through its saved request, never by repeating a new action.

`POST /api/tabletop/matches/{match_id}/playback` accepts `{ "paused": true }`
(or false for Play) under the same session authorization as seat/action writes.
`Agent_Playback.json` beside `Agent_Seats.json` stores integer `paused` and
`revision` fields; absent files mean playing, preserving existing saves. The
runner stops new automatic decisions while paused. Its existing writer-lock
guard also rejects late turn replies and browser Auto Step writes. Pause/Play
increments the revision so a reply from before that transition is discarded.
Model reactions required by a human's action remain allowed; paused automatic
actions wait for Play. Provider work never holds the table writer lock.
Removing the last model seat clears the persisted server pause under that same
writer lock and increments its revision. The browser then owns ordinary
Play/Pause again; old model proposals remain fenced by the changed seats.
Idle observations of identical human state leave the action bar DOM intact,
updating only its playback status text so expanded rules and focus survive.

`tests/test_agent_seats.py` uses deterministic injected providers with real
persisted table fights. It makes no network or CLI account calls. The lead should
run any browser checks outside the sandbox; this server lane launches no browser
and adds no table UI. Real API/local/CLI compatibility is configuration-dependent
and remains an opt-in integration check.
