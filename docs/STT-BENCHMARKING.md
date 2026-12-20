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
