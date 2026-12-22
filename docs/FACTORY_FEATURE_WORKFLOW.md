# Evidence-first Factory features

Use this optional workflow for a player-visible feature, a risky shared-mechanism
change, or a performance experiment. Do not generate another document per ability.
Put the small brief and evidence rows in the **existing** lane prompt/report or PR.
Polis remains the observer, the lead remains the scheduler, and K3 remains the
memory system. This adds no service, queue, model dependency, or approval bypass.

## Start here

After this branch is merged or checked out, invoke `/factory-feature <goal>` in
Claude Code at the repository root. The project skill is manual-only and grants
no additional tool permissions. Other workers can read this file directly.
There is no installer, hook, or configuration migration. Actual Claude CLI
invocation has not been exercised in the audit environment; the committed skill
shape and instruction safety are checked locally.

Before coding, read the applicable job brief, current repository rules and
`docs/TESTING.md`. Use the owner's existing decisions; do not ask for the same
ruling again. Escalate genuinely missing owner-level choices through the lead.

### One compact brief

```text
Goal / observable improvement:
Owner / existing job ID / exact base commit:
Smallest shared mechanism; relevant contracts and file:line references:
Non-goals; existing behavior that must remain unchanged:
Acceptance: starting state -> action -> visible/resulting state:
Failure control: what should fail before the fix, or invalidate the hypothesis:
Risk / relevant reviewer / required test and play evidence:
```

A small fix needs a few lines, not a game-design department. Use a fuller risk
analysis only where shared semantics, durable state, platform behavior or a new
interaction requires it. **Adaptive document length never means weaker release
gates.** The existing rules determine review, tooling sign-off and test scope.

## Keep context small without hiding evidence

Run the lane's tests through the Factory pipe (heavyq + pytest from `APP`
with `APP` on the path). There is no local selector or review-packet step;
the pipe receipt is the test evidence. Follow `docs/TESTING.md` for
prerequisites.

## Build and review one observable increment

Implement through existing engine/runtime seams. For a new mechanic, prove the
smallest real in-app interaction before adding polish or more scope. A separate
browser sketch can answer a design question, but is not evidence that the Factory,
Kiaju or Luanti implementation works. Do not require a new prototype for an
already-understood bug fix. Preserve ordinary game rules and save/reload/replay.

Ask the existing lead for a specialist only when the change warrants one:

| Changed concern | Review question |
| --- | --- |
| Combat/rules | Are legality, costs, consequences and replay consistent? |
| Durable state | Do failures, competing owners and reload preserve the intended transaction? |
| Player-facing behavior | Does the real build show the promised interaction, with usable feedback? |
| CI/build/selection | Does the same evidence still mean the same thing, without hiding failures? |

These are review questions, not new permanent agents. Packet path heuristics are
hints: a Python endpoint can change a UI without touching HTML, and a rules
change can affect persistence without a filename containing `save`. The lead
and reviewer must inspect the actual dependencies and preserve existing
independent confirmation and tooling-owner sign-offs.

For player-visible work, use an authorized disposable build and synthetic data,
not the live Factory port or owner saves. Record viewport/input/reproduction
steps and relevant screenshots or traces; inspect controls, errors and a real
interaction, not just page loading. No automatic screenshots, screenshot
comparison service or browser installation is added by this PR. Existing browser
and deployment playtests remain the execution route. No browser access means
**NOT ASSESSED**, not a fabricated visual pass. A simulation or agent clicking
through a page is not a human judgment that the game is fun.

## Evidence and handoff

Use these rows in the existing report, not another state database:

| Acceptance criterion | Code status | Verification status | Evidence / exact source identity |
| --- | --- | --- | --- |
| Concrete outcome | implemented / missing | passed / failed / not assessed / not applicable with reason | command, receipt, observation or unresolved blocker |

Keep automated verification, observed visual behavior and human play judgment
separate. A feature is not complete merely because files exist. Resume by
reading the existing brief, actual Git diff and evidence identities. Record the
next unresolved action in the normal report/K3 path; do not start a parallel
progress-file or memory hierarchy.

For performance, alternate baseline/candidate measurements on equivalent inputs,
keep output semantics equal, retain sample times and separate warm/cold effects.
Report component latency separately from whole-app latency. Measure tokens and
failed/abandoned attempts per verified delivered change before claiming cheaper
builds or better merge yield. A smaller JSON summary is not a measured token or
cost reduction. Stop or revise an experiment when evidence rejects its premise;
no arbitrary time cap or fixed number of attempts replaces the owner's decision.

The finish goes through the current review, guard, integration, test and deploy
pipeline. A clean Git merge, a non-draft PR, and passing focused tests are three
different facts; none cancels an outstanding release gate. Do not merge, deploy,
start paid models or modify host configuration on the strength of this workflow.

## Provenance and deliberate omissions

This is an original, small adaptation of selected ideas, not imported software:

- [Game Studios prototype workflow](https://github.com/Donchitos/Claude-Code-Game-Studios/blob/abc0de79d6ceb0b5d7aa693945849b3937afbe6a/.claude/skills/prototype/SKILL.md): short brief, observable build, explicit unassessed play. We do not import its role roster, hooks, browser scripts, generic engine route, fixed pivot limit or permission grants.
- [Aider repository maps](https://aider.chat/docs/repomap.html): concise navigation to relevant source. The packet is not Aider's graph-ranked symbol map; no second index is installed.
- [Anthropic context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents): retrieve detailed evidence when needed rather than putting everything in every prompt.
- [Anthropic long-running harnesses](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents): explicit acceptance and honest handoff. Existing reports and K3 provide continuity; no competing harness is installed.
- [Claude Code skill reference](https://code.claude.com/docs/en/skills): project-local, manual invocation. The local host version must support this format.

These sources suggest engineering practices, not proof that this change improves
production delivery. The [audit](audits/2026-11-13-studio-workflow/README.md)
separates actual implementation, local evidence and remaining acceptance.
