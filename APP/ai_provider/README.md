# `APP/ai_provider` — provider profiles, secrets, and the agent bridge

This package owns the application's optional AI transport. It builds one
OpenAI-compatible Chat Completions request, sends it, and returns the parsed
JSON object. It never grants the answer mechanical authority: every caller still
validates IDs, schemas, and evidence.

## Provider profiles

`PROVIDER_PROFILES` in `service.py` defines the selectable profiles:

| profile | transport | credential |
| --- | --- | --- |
| `openai`, `deepseek`, `custom` | HTTPS Chat Completions | protected key file or environment variable (`secrets.py`) |
| `local`, `lemonade` | loopback HTTP only | none (`secret.source="loopback_no_key"`) |
| `agent` | no network call at all | none (`secret.source="agent_no_key"`) |

`AIProviderService.complete_json` is the single JSON transport seam. It
validates the caller's inputs, builds the canonical request bytes, applies the
exact `response_format` schema, and returns one JSON object plus bounded hash,
usage, timing, and finish-reason evidence.

## The agent bridge

The bridge lets a **harness-held agent** answer a request instead of a
configured provider or a local model. The agent is any local process with a
shell — an agent CLI, a DeepSeek harness, a script — and its own harness already
holds whatever model session it uses (subscription OAuth, an API key, a local
model). No key, token, or session material enters this application.

Flow:

1. A caller invokes `complete_json` while `agent` is selected. The service
   records the pending `ai_provider_runs` row and inserts one
   `ai_agent_requests` row holding the **exact** OpenAI-compatible body a model
   would have received: `model`, `messages[]` (system + user), `response_format`
   with the JSON schema, `max_tokens`, `stream`, and any temperature.
2. The service polls that request every second up to the saved
   `agent_wait_seconds` (default 300, range 10-3600).
3. An agent claims the request and posts one JSON answer. The server strips a
   surrounding Markdown fence, parses the JSON, and validates it through the
   **same** Draft 2020-12 schema gate a provider answer goes through.
4. A valid answer moves the request to `ANSWERED`; the waiting caller consumes
   it (`CONSUMED`), finishes the run exactly like a provider success, and
   returns with the agent identity (`model = "agent:<agent_id>:<agent_model>"`).

### States

`PENDING` → `CLAIMED` → `ANSWERED` → `CONSUMED`, plus `REJECTED` (the agent
declined with a reason) and `EXPIRED` (a lease that was never answered).
Leases are bounded (`lease_seconds`, 30-3600) and are enforced with one
conditional `UPDATE`, so exactly one of many competing claimers can hold a
request. An expired lease can be claimed again.

### Error codes

| code | HTTP | meaning |
| --- | --- | --- |
| `AI_AGENT_AWAITING_RESPONSE` | 409 | not answered within the wait: the request stays `PENDING` |
| `AI_AGENT_RESPONSE_SCHEMA_INVALID` | 422 | answer failed the request schema; errors are returned and the request returns to `PENDING` for a retry |
| `AI_AGENT_RESPONSE_INVALID_JSON` | 422 | answer body is not one JSON object |
| `AI_AGENT_RESPONSE_TOO_LARGE` | 413 | answer exceeded `8 × max_tokens` characters of body |
| `AI_AGENT_REQUEST_HASH_MISMATCH` | 409 | answer was authored against different request bytes |
| `AI_AGENT_REQUEST_CLAIMED` | 409 | another agent holds the live lease |
| `AI_AGENT_CLAIM_OWNER_MISMATCH` | 409 | only the claiming agent may answer |
| `AI_AGENT_REQUEST_REJECTED` | 409 | the agent declined; the reason is returned to the caller |
| `AI_AGENT_API_KEY_NOT_REQUIRED` | 400 | the bridge holds no key, so no key can be stored |

### Re-drive contract

`AI_AGENT_AWAITING_RESPONSE` means **"not yet"**, never "failed":

- The request stays `PENDING`; nothing is consumed and no run is marked failed.
- Re-driving the same step reuses the recorded `ai_provider_runs` row (matched
  by the exact request fingerprint) and waits on the **same** request. It never
  prompts a second time.
- If the answer landed after the caller gave up, the re-drive finds the
  `ANSWERED` request, consumes it, and completes the run.
- After a completed run, every further re-drive replays the recorded receipt
  with `idempotent: true` and makes no provider or agent call.
- A `REJECTED` step stays declined: the caller receives the agent's reason and
  the request is not re-prompted.
- If the saved settings changed since the recorded run, the transport raises
  `AI_PROVIDER_REQUEST_CHANGED` (409) instead of silently reusing a receipt for
  different request bytes.

### Routes (loopback, like every other provider route)

```
GET  /api/ai-provider/agent/status
GET  /api/ai-provider/agent/requests?state=&limit=
GET  /api/ai-provider/agent/requests/{request_id}
POST /api/ai-provider/agent/requests/{request_id}/claim   {agent_id, lease_seconds?}
POST /api/ai-provider/agent/requests/{request_id}/answer  {agent_id, agent_model, request_sha256, response_text}
POST /api/ai-provider/agent/requests/{request_id}/reject  {agent_id, reason}
```

`GET /api/ai-provider` reports `ready`, `readiness_state`
(`AGENT_BRIDGE_READY`), `secret {present, source:"agent_no_key"}`, and
`agent_bridge {pending, claimed, answered, oldest_pending_at, wait_seconds}`.

## Client

`APP/tools/agent_bridge_client.py` is a stdlib-only client (no model calls of
its own):

```
python APP/tools/agent_bridge_client.py list --state PENDING
python APP/tools/agent_bridge_client.py show <request_id> --out DIR   # request.json, prompt.md, schema.json, meta.json
python APP/tools/agent_bridge_client.py answer <request_id> --file resp.json --agent-id luna --model claude-sonnet-4.5
python APP/tools/agent_bridge_client.py reject <request_id> --agent-id luna --reason "..."
python APP/tools/agent_bridge_client.py watch --out DIR
```

`show` renders the request messages exactly as the model would have seen them;
`answer` posts your own harness's JSON back for server-side schema validation.

## Schema evolution note

`AgentRequestBridge.ensure_schema` adds the `ai_agent_requests` table, the
`ai_provider_settings.agent_wait_seconds` column, and the
`ai_provider_runs.call_key` column (rebuilding that one bounded audit table so
`prompt_id`/`project_id` may be NULL for the non-Stage-1 factory steps). This is
deliberate: every unapplied file in `migrations/` makes `Database.migrate()`
copy the whole live database to `backups/` first, and the owner forbade copying
the 11.2 GB production database for this change. The statements are additive and
idempotent, matching the runtime `_ensure_schema` pattern already used by
`character_library_archive/service.py`.
