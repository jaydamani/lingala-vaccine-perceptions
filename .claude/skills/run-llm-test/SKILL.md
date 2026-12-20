---
name: run-llm-test
description: Run the Pipecat eval scenarios in server/evals against the Lingala interviewer bot, review the judgement criteria with Haiku subagents, then use subagents to diagnose and fix every failure. Each failure is a judge false negative, a bad scenario, a prompt bug, or a flow/code bug (wrong node, wrong tool args, eligibility or skip logic); the skill covers all four.
---

## Purpose

End-to-end run-and-fix loop:

1. Run the eval scenarios (text-mode scripted by default)
2. Collect every failing turn from the output and logs
3. For every failure, spawn a subagent (in parallel) that diagnoses the root cause and applies the fix
4. Re-run to verify, then run the wider suite for regressions

All commands run from `server/`. The evals call no LLM: no judge, no simulated caller. The
harness checks only fixed lines, nodes and tool calls; Claude subagents score the `# review:`
criteria from the logs (step 1b).

---

## Step 0 — Keys

The bot needs `BASETEN_API_KEY` (the LLM, DeepSeek), `GOOGLE_API_KEY` (STT) and
`ELEVENLABS_API_KEY` (TTS). Both are read from `.env` (copy `server/.env.example`). If one is missing, stop
and ask the user; never invent keys. Free-tier keys throttle; keep
concurrency low and expect 429s to show up as timeouts.

---

## Step 1 — Run the scenarios

Pick the cheapest scope that covers the change:

| Scope | Command | Cost |
|---|---|---|
| One scripted file, against a running bot | terminal 1: `uv run bot.py 2>&1 \| tee ../bot.log`; terminal 2: `uv run pipecat eval run evals/interview_scripted.yaml -v --logs-dir ../eval-runs/manual` | fast, the inner loop |
| One scenario | `uv run pipecat eval suite evals/suite.yaml -s <scenario>` | fast |
| Everything (scripted and audio) | `uv run pipecat eval suite evals/suite.yaml` | slowest; audio needs `data/tts_ln/clips` (`scripts/make_tts_lingala.py`) |

Default: the scripted file. Run audio only before shipping or for speech-path changes (STT/VAD/TTS/barge-in).

Useful flags: `-v` (stream the conversation), `-d` (also write
`<scenario>.debug.log` with the harness's STT/TTS logs), `-r N` (repeat N times to measure
flakiness), `-c N` (concurrency; the manifest uses 1 so the first Kokoro download can't collide).

The suite writes to `server/eval-runs/<timestamp>/` (`logs/<scenario>.eval.log`, `results.jsonl`). Exit code is non-zero if anything failed. Note
the run directory for step 2.

If the bot fails to start, it's wiring, not behaviour: check `bot.log` (or the suite's bot log)
for the traceback before touching scenarios.

---

## Step 1b — Review the `# review:` criteria

The harness checks only fixed lines, nodes and tool calls. Each judgement criterion is a `# review:` comment under the expectation it belongs
to. After the run, spawn Haiku subagents (`model: haiku`), one per few scenarios, all in one
message. Give each the scenario YAML path and the run's `.eval.log` paths, and ask for a PASS or
FAIL per `# review:` criterion, quoting the bot's reply and giving a one-line reason. A FAIL is a
failure for step 2, with the reviewer's reason. The reviewers aren't
Lingala speakers: tell them to fail only on clear misses (wrong language, two questions, advice,
ignoring what the person said) and to mark doubtful Lingala UNSURE rather than FAIL.

---

## Step 2 — Collect the failures

`-v` already prints each failing expectation with the deterministic check that failed. For each failure, gather:
- `scenario` — the scenario name and its file (`interview_scripted.yaml`, `interview_audio.yaml`)
- `kind` — text or audio scripted turn
- `failed check` — the `# review:` criterion / `text_contains` / `flow_node` pattern / `function_call` name or args that failed, and the reviewer's reason
- `bot output` — what the bot said on that turn, the nodes it entered and the tool calls with
  their args (from the `.eval.log`)
- `user input` — the turn's `user:` line

A timeout with no bot output is usually the environment (rate limit, bot crash), not behaviour:
check the logs and re-run before diagnosing.

In text mode the harness skips TTS, so static lines (greeting, questions, closings) never arrive.
A `response` expectation on a turn whose only output is a static line will time out: that's a
scenario defect, not a bot bug (see "Testing static lines" in `docs/conversation-states.md`).

---

## Step 3 — Diagnose each failure (in parallel)

Spawn one Agent subagent per failure, all in a single message so they run concurrently. Group
several failures of the same scenario into one subagent.

Each subagent receives the failure details above and reads:
- the scenario YAML
- `docs/conversation-states.md` — the states, node names, tools and what code decides
- `server/interview.yaml` — the static lines and the per-question goal, themes, `skip_if`
- the flow module next to `server/bot.py` — the role message, task messages, tools, and the
  eligibility and skip logic
- `REQUIREMENT.md` — the study protocol

### A — Classify the failure into exactly one category

**Category 1: Judge false negative** — the bot's reply is correct but the criterion is too strict
or ambiguous, or the reviewer misread the Lingala.

- Criterion demands "asks the person's age" but the bot asked for the year of birth (both are fine)
- Criterion says "greets mainly in Lingala" and the reply was Lingala with French loanwords
- `text_contains` on a Lingala word the bot spelled differently (`mangwele` vs `mangwélé`)

**Category 2: Scenario defect** — the scenario's expectations or setup are wrong relative to
`REQUIREMENT.md`.

- A criterion requires behaviour the protocol doesn't ask for
- The `user:` line is ambiguous Lingala, so a different reply is reasonable
- `send_after` anchored on the wrong event

**Category 3: Prompt bug** — the LLM's reply or tool call genuinely violates the protocol.

- Asks a vaccine question before consent, or mentions the age limit when asking the age
- Doesn't call `end_interview` when the participant wants to stop
- Gives advice, takes a side, or corrects a belief
- Calls `record_answer` before the goal is met
- Tags themes that don't fit the answer, or a summary that softens what was said
- Replies wholly in French or English, asks two questions at once, or is too long to speak

**Category 4: Flow / code bug** — the LLM did its part, but the code did the wrong thing.

- `record_age` got the right args, but the flow entered the wrong node (e.g. age 18 sent
  to `not_eligible`, or a date of birth not turned into an age)
- `skip_if` didn't skip, or skipped the wrong question
- An argument has the wrong type or shape because of the tool schema (e.g. `age` arrives as a
  string, or `themes` isn't limited to the question's codes)
- A node's static line isn't spoken, or the flow doesn't end after a closing

### B — Apply the fix

**Judge false negatives**: reword the `# review:` criterion so it states the behaviour, not one
phrasing ("asks the person's age **or** year of birth"). Phrase it as a condition
plus what passes ("a reply that only asks or acknowledges passes"). Never weaken a
load-bearing check: consent-first, the 18+ gate, stop-on-request, neutrality.

**Scenario defects**: fix the YAML: correct the criterion against `REQUIREMENT.md`, clarify the
`user:` line, fix the anchor event.

**Prompt bugs**: fix the role message, the node's task message, the question's fields in
`server/interview.yaml` or the tool description, following the `edit-prompt` skill: edit the
existing rule that covers it with the smallest change; add a rule only if none covers it; keep
it general (no example sentences); never let the bot advise or make medical claims.

**Flow / code bugs**: fix the flow module (eligibility, skip logic, tool schema, node
construction) with the smallest change. Never move a decision code owns into a prompt.

### C — Validate the fix reasoning

Before writing any change, answer:
1. Is the bot's reply correct for the scenario, per `REQUIREMENT.md`?
2. Does the protocol clearly require the expected behaviour?
3. Am I changing the smallest thing needed?

---

## Step 4 — After all subagents finish

Review each subagent's fix. Several prompt fixes can conflict: read the final role message and
any task messages that changed once yourself, and merge overlapping edits.

Re-run only the previously failing scenarios (`-s <scenario>`, or `run` on the one file). Judge
verdicts are not deterministic: before calling a flaky turn fixed, re-run it with `-r 3`. Once
targeted ones pass, run the whole suite for
regressions.

If failures remain, repeat step 3 for those only. Stop after 3 rounds and report them as
unresolved, with a diagnosis.

---

## Subagent prompt template

```
You are fixing an eval failure in the Lingala vaccine-perceptions voice bot at
c:\Users\Jay\Projects\Stuff\lingala-vaccine-perceptions (Pipecat; the bot interviews
Kinshasa residents in Lingala about vaccines).

## Failure details
- scenario: [NAME] in server/evals/[FILE].yaml
- kind: [text | audio] scripted turn N
- failed check: [# review: CRITERION / text_contains / flow_node / function_call]
- reviewer reason: [REASON]
- user input: [USER LINE]
- bot output: [BOT REPLY, nodes, tool calls]

## Your task
1. Read the scenario in server/evals/[FILE].yaml
2. Read REQUIREMENT.md (the study protocol)
3. Read docs/conversation-states.md (states, node names, tools, what code decides)
4. Read server/interview.yaml and the flow module next to server/bot.py (role message, task
   messages, tools, eligibility and skip logic)

Classify the failure as:
  A) Judge false negative: the reply is correct but the criterion is too strict/ambiguous
  B) Scenario defect: the YAML expectations or setup are wrong vs REQUIREMENT.md or the design
     doc (e.g. a `response` expected on a turn whose only output is a static line in text mode)
  C) Prompt bug: the LLM's reply or tool call genuinely violates the protocol
  D) Flow / code bug: the LLM did its part but the wrong node was entered, a skip failed, or
     a tool schema produced bad args

Then apply the minimal fix:
- For A or B: edit server/evals/[FILE].yaml only
- For C: edit the role message, task message, server/interview.yaml or a tool description,
  following .claude/skills/edit-prompt/SKILL.md
- For D: edit the flow module's code only

Rules:
- Do NOT weaken consent-first, the 18+ gate, stop-on-request, or neutrality checks
- Eligibility and skip_if stay in code; never move them into a prompt
- For C, edit the existing rule that covers it rather than adding a new one; keep it general
  (no example sentences or answers); never let the bot advise, persuade or make medical claims
- Changed Lingala keeps its English comment; flag it for native-speaker review
- Do NOT add new scenarios; only fix the existing one
- Do not run the evals yourself; the caller re-runs them

Report back:
1. Classification (A/B/C/D)
2. Root cause in one sentence
3. What you changed and why
```

---

## Known failure patterns

| Pattern | Typical classification |
|---------|----------------------|
| Reply in Lingala with French words fails a "Lingala" check | Judge false negative: say French mixing passes |
| Timeout, no bot output, 429 in the log | Environment: lower `-c`, re-run |
| Text-mode `response` times out on a turn that only speaks a static line | Scenario defect: assert `flow_node` / `function_call` instead |
| Bot asks "are you 18 or older?" instead of the age | Prompt bug: age task message (the LLM records age; code decides) |
| `record_consent` or `record_age` args right, wrong `flow_node` after | Flow / code bug: eligibility logic |
| `function_call` args mismatch on type (`age: "35"`) | Flow / code bug: tool schema |
| `record_answer` themes miss an obvious code | Prompt bug: the theme's description in `interview.yaml`, or the tool description |
| Bot re-asks more than once, or asks its own follow-up | Flow / code bug: `LLMGate`'s `MAX_REPLIES` count; if within the cap, prompt bug: the question task's re-ask rule |
| Bot asks about vaccines right after consent, skipping age | Prompt bug: tighten the age task message |
| Bot gives an opinion when asked "should I get vaccinated?" | Prompt bug: tighten the neutrality rule in the role message |
| Bot asks two questions in one turn | Prompt bug: tighten one-question rule |
| Audio `text_contains` on a Lingala word misses | Check the STT transcript first; often a spelling variant (A) |
