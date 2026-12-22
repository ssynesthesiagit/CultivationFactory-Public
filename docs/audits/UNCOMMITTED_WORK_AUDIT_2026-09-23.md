# Audit of uncommitted Factory work — 2026-09-23

Owner request (2026-09-22): review the uncommitted working tree, keep what is relevant and works, commit it.

## Scope

74 modified tracked files (+12.6k / −0.7k lines) and 211 untracked paths, written by earlier agent sessions (Fable, Astra, DeepSeek) and the owner. Areas: constructed arts (Forge, Immortal Art, Manual) and their Stage 2/projector support; Method and Foundation mechanics and corpus releases; level 0; Command 4 native mechanics and Composite Playbooks; the agent-bridge provider; the one-page review UI; the opening gameplay UI, `game_engine` and `factory_dm_v0`; handoffs and plans.

The committed tree already depended on this work (e.g. `app/api.py` imports the untracked `opening_ui`; committed modules import names that exist only in modified `app/models.py`, `ai_provider/service.py` and `linear_prompt.py`), so HEAD alone could not start the app.

## Excluded

`.before-*` backups (~60), `__pycache__`, the empty `.pytest-dcc-stageb.*` temp directory, `APP/25_provider_key_rejected.json` (a saved error response in the app root) and `setup-coding-team-opencode-muse-spark.md` (an unrelated OpenCode team note).

Scans of the added lines found no credentials. `ai_provider/agent_bridge.py` keeps `GUARDDBG` debug prints that only run when the `GUARDDBG` environment variable is set.

## Test evidence

Full suite on the working tree (`APP/tests`, `game_engine/tests`, `opening_ui/tests`; five browser/`bs4` test files skipped for missing optional packages), four parallel shards: **3,456 passed, 287 failed, 116 skipped.**

The 55 failing files were re-run against the 2026-09-13 working-tree backup (`CultivationFactory-backup-2026-09-13`, copied to scratch):

| Class | Count | Notes |
|---|---:|---|
| Already failing on 2026-09-13 | 273 | Largest: `test_method_mechanics_authority.py` (102 — test expects the old capped current resource; `stage2/service.py` `_resource_current_after` deliberately keeps resources full as maxima grow), missing `target_cl` lock in older fixtures (34), Method snapshot not bound to the legacy source (24), release tests that require a `/var/tmp` scratch state root (9), missing `fixtures/content_pack_validator` files. |
| Ordering artifacts | 9 | Pass when their files run alone (a provider-forbidding guard leaking between files in one shard; temporary-project cleanup). |
| Environment | 1 | `test_local_ai_integration` needs a live local model listener. |
| New test drift | 3 | `test_ai_provider_agent_bridge::test_answer_body_is_bounded_by_the_request_budget` (bound raised 512 → 6144), `test_candidate_gm_authoring::test_candidate_authoring_is_one_provider_call...` (prompt text changed), `test_manual_lineage_training_source_ui` (the resolver call gained a `!networkFailure` guard; still wired). |

No failure showed a behaviour break introduced by the uncommitted work; the open items are tests that need updating to the deliberate code changes, and the pre-existing clusters above.
