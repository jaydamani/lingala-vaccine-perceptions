"""Factories for evals/interview_e2e.yaml: DeepSeek plays the caller and judges,
ElevenLabs speaks the caller's turns, Gemini Transcribe Live transcribes the bot.

Same keys as the bot. Run from server/ with PYTHONPATH=. so `evals.deepseek` imports.
"""

import asyncio
import os

from dotenv import load_dotenv

load_dotenv()


def llm(config):
    """OpenAI-compatible DeepSeek V4 Flash on Baseten, for `simulator` / `judge.eval`."""
    from pipecat.services.baseten.llm import BasetenLLMService

    return BasetenLLMService(
        api_key=os.environ["BASETEN_API_KEY"],
        settings=BasetenLLMService.Settings(
            model=config.get("model") or "deepseek-ai/DeepSeek-V4-Flash-0731"
        ),
    )


def voice(config):
    """ElevenLabs HTTP TTS for `user.speech` (the harness can't drive a WebSocket TTS)."""
    import aiohttp
    from pipecat.services.elevenlabs.tts import ElevenLabsHttpTTSService

    return ElevenLabsHttpTTSService(
        api_key=os.environ["ELEVENLABS_API_KEY"],
        aiohttp_session=aiohttp.ClientSession(),  # ponytail: never closed; one per eval run
        settings=ElevenLabsHttpTTSService.Settings(
            voice=config["voice"], model=config.get("model") or "eleven_multilingual_v2"
        ),
    )


def gemini_stt(config):
    """gemini-transcribe-live-1 as a SegmentedSTTService, for `judge.transcription`.

    The harness needs segmented STT (to time each bot utterance); pipecat's
    GeminiSTTService streams, so each segment gets its own short Live session.
    """
    from google.genai import Client
    from google.genai.types import (
        AudioTranscriptionConfig,
        Blob,
        LanguageHints,
        LiveConnectConfig,
        Modality,
    )
    from pipecat.frames.frames import TranscriptionFrame
    from pipecat.services.google.utils import gemini_api_http_options
    from pipecat.services.settings import STTSettings
    from pipecat.services.stt_service import SegmentedSTTService
    from pipecat.utils.time import time_now_iso8601

    client = Client(
        api_key=os.environ["GOOGLE_API_KEY"], http_options=gemini_api_http_options(None)
    )
    live_config = LiveConnectConfig(
        response_modalities=[Modality.TEXT],
        input_audio_transcription=AudioTranscriptionConfig(
            language_hints=LanguageHints(language_codes=config.get("languages", ["ln", "fr"]))
        ),
    )
    model = config.get("model", "gemini-transcribe-live-1")

    class GeminiSegmentedSTT(SegmentedSTTService):
        @property
        def wants_wav_segments(self) -> bool:
            return False  # raw PCM, as the Live API takes it

        async def run_stt(self, audio: bytes):
            # One segment can be several utterances, each its own final: keep
            # them all until the session goes quiet.
            texts = []
            async with client.aio.live.connect(model=model, config=live_config) as session:
                # 100 ms chunks: one blob of short audio comes back empty.
                step = self.segment_sample_rate // 5
                for i in range(0, len(audio), step):
                    await session.send_realtime_input(
                        audio=Blob(
                            data=audio[i : i + step],
                            mime_type=f"audio/pcm;rate={self.segment_sample_rate}",
                        )
                    )
                await session.send_realtime_input(audio_stream_end=True)
                messages = session.receive().__aiter__()
                try:
                    while True:
                        # ponytail: fixed 4 s quiet = done; raise if long turns get cut
                        msg = await asyncio.wait_for(messages.__anext__(), 4 if texts else 20)
                        t = msg.server_content and msg.server_content.input_transcription
                        if t and t.text:
                            texts.append(t.text)
                except (TimeoutError, StopAsyncIteration):
                    pass
            if texts:
                yield TranscriptionFrame(" ".join(texts), "", time_now_iso8601())

    return GeminiSegmentedSTT(settings=STTSettings(model=model, language=None))
