# STT Benchmarking for Lingala

A quick baseline to see which speech-to-text (STT) services can handle Lingala, for the voice agent in [REQUIREMENT.md](../REQUIREMENT.md). You don't need to know Lingala: each clip comes with its expected text, and the benchmark compares the STT output against it.

## What we measure

We use the [`stt-benchmark`](../stt-benchmark/) submodule, a fork of Pipecat's benchmark set up for Lingala/French. It measures:

- **Semantic WER:** how many words the service got wrong in ways that change the meaning. Claude does the comparison, or a free local plain-WER count when no Anthropic key is set. Lower is better.
- **TTFS:** how long after the speaker stops the full transcript arrives. Lower is better.

## Dataset

We use **[Google FLEURS](https://huggingface.co/datasets/google/fleurs)** (Lingala, `ln_cd`): native speakers reading sentences aloud. It's licensed CC-BY-4.0 and needs no account or access request.

The reference text is the sentence each speaker was asked to read. It was written by human translators, not transcribed from the recording, so a speaker's occasional misread will count as an error.

Other options we looked at:

| Dataset | Why not |
|---|---|
| MALOBA | Gated: you request access and wait for approval. Mostly radio recordings, so speaker consent is unclear. Worth revisiting later, because it has real Lingala/French code-switching. |
| Mozilla Common Voice / Data Collective | Has no Lingala audio. Lingala was never opened for recording. |

**Limitations:** FLEURS is read speech, with no French code-switching and no vaccine vocabulary. Treat the results as a best case.

## Services

We only test services with a free tier, so the baseline costs nothing beyond the scoring step:

| Service keys (`--services`) | Free tier | Key |
|---|---|---|
| `elevenlabs`, `elevenlabs_http` | ElevenLabs free plan: a few hours of Scribe transcription a month, non-commercial use only | `ELEVENLABS_API_KEY` |
| `gladia` | Gladia free credits for new accounts. Uses the Solaria-1 model, with Lingala/French code-switching. | `GLADIA_API_KEY` |
| `google_gemini_transcribe_live_1`, `google_gemini_3_5_transcribe_live` | Gemini API free tier from [AI Studio](https://aistudio.google.com/apikey). Google may use free-tier data to improve its products, which is fine for public FLEURS audio. | `GOOGLE_API_KEY` |

Scoring (`stt-benchmark wer`) uses Claude when `ANTHROPIC_API_KEY` is set. That isn't free, but 50 clips cost very little. Without the key, it falls back to **plain WER**, computed locally for free. Plain WER counts every word difference, including spelling variants, so its numbers run higher and can't be compared with semantic WER. Don't mix the two in one comparison.

OpenAI and Soniox are also set up for Lingala/French in the fork but have no free credits for new accounts, so they're left out.

## Steps

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
# 1. Download 50 Lingala clips (about 12 min of audio) into data/fleurs_ln/
python scripts/fetch_fleurs_lingala.py

# 2. Install and add keys to .env: ANTHROPIC_API_KEY (optional), ELEVENLABS_API_KEY, GLADIA_API_KEY, GOOGLE_API_KEY
cd stt-benchmark
uv sync
cp env.example .env

# 3. Import the clips into the benchmark
uv run python scripts/import_samples.py ../data/fleurs_ln/manifest.csv

# 4. Run, score, report
uv run stt-benchmark run --services elevenlabs,elevenlabs_http,gladia,google_gemini_transcribe_live_1,google_gemini_3_5_transcribe_live
uv run stt-benchmark wer
uv run stt-benchmark report
```

Don't run `stt-benchmark download` or `stt-benchmark ground-truth`. The first adds the default English dataset. The second replaces our reference text with Gemini output.

## Reading the results

- **Pooled WER** over about 50% means the service doesn't really support Lingala. Under about 30% is usable for this project.
- With only 50 clips, small differences between services are noise.
- Look at `uv run stt-benchmark report --service <name> --errors 10` to compare outputs with the reference by eye. French or English words that aren't in the reference are a bad sign.

## Results (2026-12-20)

**Selected: `google_gemini_transcribe_live_1`.** It's the only service under the 30% bar, on both scores below.

All 5 services transcribed all 50 clips. Two scores:

- **Plain WER:** from `stt-benchmark wer` with no Anthropic key, so every word difference counts, spelling variants included.
- **Reviewed WER:** Claude reviewers read every clip and counted only words whose meaning was lost or changed. Each reviewer saw one service, without its name. They also rated each clip's meaning from 0 (lost) to 5 (fully kept).

| Service | Plain WER | Reviewed WER | Clips with meaning kept (≥4 of 5) | Clips lost (≤1 of 5) | TTFS median | TTFS p95 |
|---|---|---|---|---|---|---|
| **`google_gemini_transcribe_live_1`** | **23.9%** | **9.0%** | **35/50** | 1 | 855 ms | 2329 ms |
| `elevenlabs_http` | 52.3% | 17.8% | 28/50 | 2 | 1179 ms | 2008 ms |
| `google_gemini_3_5_transcribe_live` | 54.6% | 23.8% | 20/50 | 6 | 785 ms | 1621 ms |
| `elevenlabs` | 61.4% | 25.3% | 17/50 | 5 | 675 ms | 1536 ms |
| `gladia` | 106.1% | 74.3% | 1/50 | 31 | 1566 ms | 2174 ms |

What went wrong in each service's output:

- **`google_gemini_transcribe_live_1`:** stays in Lingala (47 of 50 clips). Mostly similar-sounding words with a different meaning: "eleko" (season) heard as "eloko" (thing), "mabanga" (stones) as "mapanga" (machetes). Sometimes drops the end of a sentence or a name.
- **`elevenlabs_http`:** follows the Lingala well, but around pauses and hard words it makes up short spans in unrelated languages and scripts (Arabic, Russian, Chinese). Once it dropped the negation "te", which reverses the meaning.
- **`google_gemini_3_5_transcribe_live`:** swaps in made-up French phrases and cuts off the start or end of sentences.
- **`elevenlabs`:** often switches to Portuguese, and sometimes writes Lingala in Cyrillic letters.
- **`gladia`:** decodes the audio as French, with "Merci." filler and a French TV subtitle credit ("Sous-titrage Société Radio-Canada") in about 15 clips.

Caveats:

- The reviewers aren't Lingala speakers. They catch wrong-language output and lost meaning reliably, but not every close word choice. A gap of 2–3 points in reviewed WER between services may be noise.
- The p99 TTFS for `google_gemini_transcribe_live_1` was 9.2 s, probably because of free-tier rate limiting during the run. Measure it again before relying on its latency.
- This is read speech with no French code-switching (see Limitations). Expect higher error rates on real calls.

### Cross-check on ElevenLabs TTS audio

FLEURS is Google's own dataset, so Gemini might have an edge on it. As a check, we ran the same 5 services on 10 new vaccine-themed Lingala sentences, spoken by ElevenLabs TTS (`eleven_v4_turbo`, two built-in voices). The reference text is exactly the text sent to TTS. Two sentences mix in French, and #9 switches language mid-sentence: "Je pense que le vaccin ezali malamu, kasi nazali na mituna."

| Service | Plain WER | Clips with no differences | Our read of the transcripts |
|---|---|---|---|
| **`google_gemini_transcribe_live_1`** | **8.0%** | 6/10 | Meaning kept in all 10. Only differences are spelling and word splits ("mpona"), and "COVID zomi na libwa" written out for COVID-19. **The only service that got #9 right.** |
| `elevenlabs_http` | 17.0% | 5/10 | Good on plain Lingala. On #9 it turned "ezali malamu" into French ("est à l'imam"). |
| `google_gemini_3_5_transcribe_live` | 20.0% | 4/10 | Good on plain Lingala. On #9 it lost everything after "vaccin", and it heard "ofele" (free) as "au fait". |
| `elevenlabs` | 67.0% | 0/10 | Switches script or language: one clip came out in Korean letters (Hangul), others in French or Portuguese. |
| `gladia` | 68.0% | 0/10 | Now mostly Lingala, but word boundaries are garbled. It stopped partway through #1, dropped the negation "te" in #3, and made #9 French. |

The ranking matches FLEURS, so the choice of `google_gemini_transcribe_live_1` holds. Two caveats: 10 clips is a sanity check, not a ranking, and the TTS audio is cleaner than real calls. The code-switching result matters most for this project, since real callers will mix Lingala and French.

To regenerate the clips and rerun against a separate database:

```bash
python scripts/make_tts_lingala.py   # writes data/tts_ln/clips/ and manifest.csv
cd stt-benchmark
export STT_BENCHMARK_DATA_DIR=../data/tts_ln/stt_benchmark_data STT_BENCHMARK_AUDIO_DIR=../data/tts_ln/stt_benchmark_data/audio STT_BENCHMARK_RESULTS_DB=../data/tts_ln/stt_benchmark_data/results.db
uv run python scripts/import_samples.py ../data/tts_ln/manifest.csv
uv run stt-benchmark run -c 2 --services elevenlabs,elevenlabs_http,gladia,google_gemini_transcribe_live_1,google_gemini_3_5_transcribe_live
uv run stt-benchmark wer --services elevenlabs,elevenlabs_http,gladia,google_gemini_transcribe_live_1,google_gemini_3_5_transcribe_live
```

Pass `--services` to `wer` explicitly. Without it, a fresh database scores only `whisper`.

Results are in `data/` (gitignored): the TTS run in `data/tts_ln/stt_benchmark_data/`, and the FLEURS per-clip reviewer scores in `data/fleurs_ln/review/` (`key.json` maps letters to services).

Getting a clean run took a few extra steps:

- On Windows, set `PYTHONUTF8=1`. Without it, the benchmark's per-clip bot crashes at startup and every clip fails with `connect_failed`.
- Set `GLADIA_REGION=eu-west` if your Gladia account is in the EU. The default is `us-west`.
- The free tiers limit concurrent sessions (Gladia 2, ElevenLabs 6) and requests per minute (Gemini). With `-c 5`, some clips fail. To retry them, delete the failed rows (`delete from results where error is not null` in `stt_benchmark_data/results.db`) and run again with `-c 1`. Failed rows count as done, so without the delete they're skipped.
