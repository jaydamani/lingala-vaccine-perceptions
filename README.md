# lingala-vaccine-perceptions

A Pipecat voice agent that runs a short qualitative phone-style interview **in Lingala** about vaccine perceptions. It greets the respondent, takes verbal consent, checks they are 18+, asks open-ended questions, and closes warmly. Every call writes a structured record: the transcript, the answers with their themes, and latency figures.

The brief is in [REQUIREMENT.md](REQUIREMENT.md).

## Stack

| Part | Choice |
|---|---|
| Framework | Pipecat 1.19, cascade pipeline (STT → LLM → TTS), Pipecat Flows for the interview |
| STT | Gemini Transcribe Live (`gemini-transcribe-live-1`), Lingala + French |
| LLM | DeepSeek V4 Flash on Baseten |
| TTS | ElevenLabs (`eleven_v4_turbo`, dialogue service) |
| Transport | SmallWebRTC (browser). The eval harness and a Twilio-style WebSocket are used for testing. |
| Client | Vanilla JS (Vite): live transcript, question progress, end-of-call summary |

## Running it

You need Docker. Node is only needed for the custom client, and Python 3.11–3.14 with [uv](https://docs.astral.sh/uv/) only for running without Docker or running the tests.

### Server (Docker)

```bash
cd server
cp .env.example .env   # add GOOGLE_API_KEY, BASETEN_API_KEY and ELEVENLABS_API_KEY
docker build -t lingala-bot .
docker run --rm -p 7860:7860 --env-file .env -v "$(pwd)/calls:/app/calls" lingala-bot python bot.py --host 0.0.0.0
```

To talk to the bot, open http://localhost:7860/client in your browser and allow microphone access.

- The image's default command starts the Pipecat Cloud entry point. `python bot.py --host 0.0.0.0` overrides it to run the local server, which includes the browser test page.
- The `-v` mount keeps the call records on your machine, in `server/calls/`.

Without Docker: `uv sync && uv run bot.py`.

### Client (optional, the custom UI)

```bash
cd client
npm install
cp env.example .env.local   # defaults to localhost:7860
npm run dev                 # http://localhost:5173
```

### Call records

Each call is appended to `server/calls/<timestamp>_<id>.txt` as it happens, one line per event: the transcript, consent, age, each answer (`summary` in the respondent's own words, plus `themes`), the outcome, and a final `call_end` line with p50/p95 latency. Latency is measured from when the user stops speaking to when the bot starts. A file with no `call_end` line means the process crashed.

### Pipecat Cloud (optional)

The same image deploys to Pipecat Cloud with `server/pcc-deploy.toml`:

```bash
cd server
uv tool install "pipecat-ai[cli]" --with pipecatcloud
pipecat cloud auth login
pipecat cloud secrets set lingala-vaccine-perceptions-secrets --file .env --skip
pipecat cloud deploy --yes
```

## Testing

From `server/`:

```bash
uv run pytest                                           # code-only checks: age, re-ask cap, skip_if
uv run pipecat eval suite evals/suite.yaml              # scripted text + audio scenarios, bot spawned for you
PYTHONPATH=. uv run pipecat eval run evals/interview_e2e.yaml -v -a   # full simulated interview, audio both ways
```

- **Scripted scenarios** (`interview_scripted.yaml`, `interview_audio.yaml`) check the fixed lines, nodes and tool calls deterministically. They use no LLM judge. The judgement criteria are written as `# review:` comments and checked against the logs by Claude subagents (the `run-llm-test` skill).
- **End to end** (`interview_e2e.yaml`): a DeepSeek-played respondent ("Mama Ngalula") goes through the whole interview over audio.
- **`caller.py`**: an LLM caller phones the bot over a Twilio-style WebSocket with the same services. Afterwards, read the transcript in `calls/`.

## Design choices

**STT was picked by benchmark.** Lingala support is the hard constraint, so STT was chosen first. We benchmarked five free-tier services on 50 Google FLEURS Lingala clips, then cross-checked them on 10 vaccine-themed TTS sentences with code-switching. Gemini Transcribe Live was the only one under 30% WER (24% plain, 9% meaning-reviewed). It was also the only one that handled a mid-sentence Lingala/French switch. The others drifted into French, Portuguese, or other scripts. Details: [docs/STT-BENCHMARKING.md](docs/STT-BENCHMARKING.md).

**The interview is a state machine, and the script is data.** Pipecat Flows nodes: `consent → age → question_<id>… → closing`, plus `not_eligible`. The script (greeting, consent, questions, theme codes, closings, silence prompts) lives in [server/interview.yaml](server/interview.yaml), and the logic lives in [server/interview.py](server/interview.py). Full spec: [docs/conversation-states.md](docs/conversation-states.md).

**Fixed lines are spoken word for word, and the LLM does as little as possible.** The greeting, consent, age question, questions and closings are pre-written Lingala, pushed straight to TTS. The LLM never writes them, so the wording stays reviewed and neutral. The LLM only reads replies, re-asks a vague answer once, and calls the tool that records the answer and tags its themes.

**Decisions are made in code, not by the LLM.** The LLM reports consent and the stated age or date of birth. Code computes the age and applies the 18+ rule (the bot never tells the respondent what the limit is). It also applies `skip_if` (for example, skip the children questions when the respondent has no children). A gate caps each question at two replies, after which the LLM is forced to record.

**Follow-ups are scripted.** Early versions let the LLM write its own follow-ups. They were inconsistent and hard to test. The final design turns each worthwhile follow-up into its own question in the YAML, with `skip_if` deciding whether it applies.

**Neutral researcher persona.** The bot never recommends vaccination or argues against it, and never corrects misinformation (it is data). It sends medical questions to a *centre de santé*. It speaks Lingala, keeps the respondent's French words, and switches to French only if the respondent does. Answers are recorded in the respondent's own words and language, not translated.

**Turn-taking.** The bot waits for the respondent's "Allo?" (or about 2 s of silence) before greeting. The respondent is muted during the greeting and consent only; after that the bot can be interrupted. After about 8 s of silence the bot re-prompts once, then says goodbye.

**LLM: DeepSeek V4 Flash on Baseten.** It was chosen for speed: Pipecat's benchmark measured a median of about 680 ms on Baseten. Set `BASETEN_MODEL` to use a different model.

## Known limitations

- **Voice:** the ElevenLabs free plan blocks the African-accented library voices (for example Mbayo), so the default is a stock voice with an American accent. To use a different voice, set `ELEVENLABS_VOICE_ID` (needs a paid plan).
- The Lingala script was written by a non-native speaker and should be reviewed by a native speaker.
- The STT benchmark used read speech. Expect higher error rates on real, noisy, code-switched calls.

## Repo layout

```
server/
  bot.py              pipeline, transport, silence handling, call record wiring
  interview.py        Flows nodes, tools, LLM gate, CallRecord
  interview.yaml      the interview script (Lingala, with English glosses)
  caller.py           LLM caller for audio test calls
  evals/              scripted, audio and e2e scenarios
  tests/              pytest checks
client/               browser UI
docs/                 STT benchmark write-up, conversation-state spec
scripts/              FLEURS fetch and TTS test-set generation for the STT benchmark
stt-benchmark/        submodule: Pipecat STT benchmark fork for Lingala/French
.claude/skills/       edit-prompt and run-llm-test skills for working on the bot with Claude Code
```
