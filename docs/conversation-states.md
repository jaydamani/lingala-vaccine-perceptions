# Conversation states

The interviewer is a Pipecat Flows state machine. Each state is a node with its own prompt and tools, and a tool call moves the call to the next node. Fixed lines (greeting, consent, age question, main questions, silence prompts, closings) are spoken word for word: pushed as an LLM response (`say` in `server/interview.py`), so they reach the LLM context and text-mode evals. The LLM only reads answers, re-asks a vague answer once, and summarises and codes answers. The script lives in `server/interview.yaml` (code in `server/interview.py`).

Status: implemented in `server/interview.py` and `server/bot.py`.

## Flow

```
connect -> wait for "Allo?" to end, or ~2 s of silence
        -> [greeting + consent]  (user muted)
CONSENT --record_consent--> no  -> NOT_ELIGIBLE (declined)
        |                   yes -> [age question]
AGE     --record_age------> < min_age -> NOT_ELIGIBLE (under age)
        |                   ok  -> [question 1]
QUESTION i --record_answer--> next question not skipped -> [question j] -> QUESTION j
                          \-> none left -> CLOSING

end_interview(reason): any node after the greeting -> CLOSING (early-stop line)
silence: re-prompt once, then goodbye + end
```

## Nodes

### `consent`

- **Says:** the greeting, then the consent question.
- **LLM:** records the answer. If asked "who are you?" or similar, it answers using only facts in the consent text, then asks again. A "maybe" gets one re-ask.
- **Tool:** `record_consent(consented, consent_quote)`
- **Next:** yes → `age`, no → `not_eligible`

### `age`

- **Says:** the age question.
- **LLM:** records what was said, and never mentions the age limit.
- **Tool:** `record_age(age, date_of_birth)`. Either can be null.
- **Next:** code computes the age. If it's missing, the tool returns an error and the LLM asks again. Below `min_age` → `not_eligible`, otherwise the first question.

### `question_<id>`

- **Says:** the question text.
- **LLM:** records the answer; a vague answer gets one re-ask first (see [Question prompt](#question-prompt)). There are no LLM follow-up questions: anything worth asking is its own question in `server/interview.yaml`, with `skip_if` deciding whether it applies.
- **Tool:** `record_answer(summary, themes)`. `themes` only accepts this question's codes.
- **Next:** the next question that isn't skipped, or `closing` if none are left.

### `not_eligible` and `closing`

- **Says:** the matching closing line (`declined`, `under_age`, `completed` or `stopped_early`), then ends the call.
- **LLM:** not used.

### Rules for all nodes

- After speaking its fixed line, every node waits for the respondent (`respond_immediately: false`).
- Nothing is said between questions. The next fixed question is the transition.
- Context strategy is `APPEND`, so the LLM can see earlier answers.
- `skip_if` is checked by code: skip the question if the named earlier question was tagged with that theme. If that question was never answered, nothing is skipped.
- Each question takes at most two replies (`MAX_REPLIES`: the answer plus one re-ask if it was vague), enforced by code (`LLMGate`): once reached, the task message is swapped for one that only says to record, and the LLM run requires a tool call (`record_answer`, or `end_interview` if they want to stop).

## Opening

- The bot doesn't speak on connect. It starts when the respondent's first turn ends, or after ~2 s of silence. That first turn isn't sent to the LLM.
- `FirstSpeechUserMuteStrategy` mutes the user during the greeting and consent only. Everything after that is interruptible.

## Silence

- No reply for ~8 s: 1st time `silence.reprompt`, 2nd time in a row `silence.goodbye` + end.
- Sound but no words: `silence.not_heard`. Counts towards the same limit.
- A turn with words resets the count.

## Global behaviour

| Situation | Handling |
|---|---|
| Wants to stop | `end_interview(reason)` → `closing`. Answers so far are kept. |
| Medical advice | Not a doctor, points to a *centre de santé*, back to the question. |
| Misinformation | Not corrected; it's data. |
| Code-switching | Reply in Lingala, keep their French terms. Full French only if they switch. |

These live in the shared role message, with the persona, neutrality rules and the voice-safe sentence.

## Question prompt

Built from the question's YAML entry:

```
You just asked: "<text>"
Goal: <goal>

After each reply, do the first of these that applies:
1. They ask you to repeat the question: repeat it exactly as quoted above.
2. The reply is vague, one word or unsure: ask the question once more in other
   words, as one short question. Never suggest an answer or list options.
3. Otherwise: call record_answer and say nothing.

Themes you can tag:
- <code>: <description>
```

