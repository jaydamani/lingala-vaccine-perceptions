---
name: edit-prompt
description: Edit the Lingala vaccine-perceptions interviewer's behaviour safely: the shared role message, a node's task message, the question script in server/interview.yaml, or a tool description. Enforces reuse-and-edit over adding rules, keeps instructions general so the model doesn't parrot examples, keeps the interviewer neutral, and keeps eligibility decisions in code. Use whenever changing the bot's behaviour via its prompts or interview script.
---

## Purpose

Change how the interviewer behaves **without** bloating its prompts, contradicting an existing
rule, moving a decision code owns into the LLM, or opening new ways for the bot to give advice or
make claims.

The bot is a Pipecat Flows state machine. The design, with node names and tools, is
`docs/conversation-states.md`; read it first. Behaviour lives in four kinds of places:

| What | Where | Holds |
|---|---|---|
| **Role message** | `ROLE` in `server/interview.py`, set by the first node and kept by every node | persona, neutrality, Lingala/French rule, medical-advice and stop rules, the voice-safe sentence |
| **Task message** of a node | `server/interview.py` (`consent`, `age`), or rendered from `interview.yaml` (`question_<id>`) | what to do in this state and when to call its tool |
| **Question script** | `server/interview.yaml` | static lines (greeting, questions, closings), per-question `goal`, `themes`, `skip_if`, and `min_age` |
| **Tool descriptions** | `server/interview.py` (`record_consent`, `record_age`, `record_answer`, `end_interview`) | what each argument means, and when to call it |

Static lines (`greeting`, `closing.*`, each question's `text`) are spoken word for word: they are
not prompts. Eligibility (consent and age ≥ `min_age`) and `skip_if` are decided **in code**, not
by the LLM.

The spec is `REQUIREMENT.md` at the repo root. The evals in `server/evals/` encode it.

The default outcome of this skill is **a small edit to one existing rule or field**, not a new
rule. Adding text is the last resort.

---

## Step 0: Read the current state first (do NOT write anything yet)

Never edit from memory; the prompts and script change often.

1. Read `docs/conversation-states.md`, the role message, the task message of the node involved,
   and the relevant entry in `server/interview.yaml`, not just the line you think is wrong.
2. Read the relevant part of `REQUIREMENT.md` so the change matches the study protocol.
3. Find the eval turn(s) that cover the behaviour (`server/evals/interview_*.yaml`).

---

## Step 1: Find the place that already covers this

**Assume something already covers it**, and find it before concluding it doesn't exist. Then
decide where the change belongs:

- **Behaviour in every state** (neutrality, language, advice, stopping, reply length): role message.
- **Behaviour in one state** (how the consent node asks for consent, when to re-ask a vague answer): that node's
  task message, or for question nodes the shared template that renders it.
- **About one question** (what to learn, which themes, when to skip it):
  that question's fields in `interview.yaml`, not the template.
- **What an argument should contain** (summary detail, theme choice, date format): the tool
  description.
- **Who is eligible or which question is skipped**: code, never a prompt. Changing the age
  cutoff means editing `min_age`.
- **The wording of a static line**: `interview.yaml` text, plus its English comment (Step 4).

Don't duplicate a rule across places. If behaviour is wrong today, it's usually because an
existing rule is too weak, ambiguous or in the wrong place, not because one is missing.

---

## Step 2: Edit that rule with the smallest change that fixes it

- Edit the existing rule or field in place with the minimal wording change. This is the expected
  outcome for almost every request.
- Do not reorder, reword or "tidy" neighbouring rules or questions you aren't changing.
- Prefer tightening an existing rule over stacking a caveat that could contradict it.

---

## Step 3: Add a new rule only as a last resort

Add one **only if nothing covers the case**. When you do:
- State explicitly (in your summary) why the existing rules didn't cover it.
- Keep it to one crisp instruction, in the place it belongs (Step 1).

---

## Step 4: Keep it general and safe (this is where prompts break)

- **No hardcoded example answers or sample sentences** in the role message, task messages,
  or `goal`. Don't bake in a scripted Lingala re-ask, a sample participant answer, a
  specific rumour or an age: the model parrots them and every interview sounds the same.
- **Stay neutral.** The bot is a researcher, not a health worker. No instruction may let it
  recommend or discourage vaccination, correct a participant's beliefs (misinformation is data)
  or make medical claims. Pointing someone to a health worker is the most it may do.
- **Keep decisions in code.** The LLM records consent and age (or date of birth) and nothing
  more: no prompt may let it judge eligibility, mention the age limit before the tool decides,
  or skip a question itself.
- **Keep the gates intact.** Consent before any study question; the age is recorded before any
  vaccine question; `end_interview` at once when the participant wants to stop.
- **Keep it speakable.** Carry over the voice-safe sentence ("Your responses will be spoken
  aloud, so avoid emojis, bullet points, or other formatting that can't be spoken.") and the
  short-reply / one-question-per-turn rules. TTS reads the output verbatim.
- **Language.** The bot replies mainly in Lingala and understands French code-switching. Don't
  add rules that push it into English or pure French.

### Editing `interview.yaml`

- **Static lines:** every Lingala line keeps its English translation as a comment directly above
  it. Change both together. Flag new or changed Lingala for a native speaker's review in your
  summary; don't present your Lingala as final.
- **Themes** are defined in full on each question (`code: description`). A code used by more than
  one question must keep the same meaning in all of them. Adding, renaming or removing a theme,
  question id or node changes what the evals assert (`record_answer` themes, `flow_node`
  names): update those scenarios in the same change.
- **No LLM follow-ups.** The LLM only re-asks a vague answer once (`MAX_REPLIES` in
  `server/interview.py`, enforced in code), then records. Something worth asking after an
  answer is its own question here, with `skip_if` on a theme of the earlier answer deciding
  whether it applies; never a prompt rule telling the LLM to probe.

---

## Step 5: After editing

- Prompts and the script are read when a session starts. A dev runner that's already up
  (`uv run bot.py`) picks the change up on the **next** session; restart it if you changed
  Python code (the flow module, tools, eligibility). `pipecat eval suite` spawns a fresh bot, so
  it always runs the new version.
- If the change alters observable behaviour, run the relevant scenarios (see the `run-llm-test`
  skill) rather than assuming it works. Text-mode scripted first, then audio.

---

## Rules

- Reuse-and-edit beats add. A new rule is the last resort, not the first move.
- Smallest diff that fixes the issue; never touch rules or questions you aren't changing.
- Put the change in the right place: role message, task message, `interview.yaml`, tool
  description, or code.
- General instructions only; no example sentences, answers, rumours or ages.
- Never let the bot advise, persuade, correct or make medical claims.
- Eligibility and skipping stay in code.
- Read the live prompts and script before every edit; don't rely on memory or this skill.

---

## Checklist

- [ ] Read the design doc, role message, the node's task message and its `interview.yaml` entry before editing
- [ ] Checked `REQUIREMENT.md` for the protocol this touches
- [ ] Confirmed whether an existing rule or field already covers the behaviour
- [ ] Put the change in the right place (Step 1)
- [ ] Edited an existing rule (default) OR justified why a new one was necessary
- [ ] No hardcoded example sentences/answers introduced
- [ ] Neutrality, consent-first, stop-on-request intact; eligibility still decided in code
- [ ] Voice-safe sentence still present in the role message
- [ ] Changed Lingala has its English comment and is flagged for native-speaker review
- [ ] Evals updated if themes, question ids or node names changed
- [ ] Ran the relevant eval scenarios
