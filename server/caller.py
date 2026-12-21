"""Audio-to-audio test call: an LLM caller phones the running bot over a
Twilio-style WebSocket, using the bot's own services (DeepSeek V4 Flash on
Baseten, Gemini Transcribe Live STT, ElevenLabs TTS). No judge: read the bot's
transcript in calls/ afterwards.

Adapted from the ai-receptionist-agent scripts/test.py.

    # terminal 1, in server/ (dummy Twilio creds: the bot's serializer needs some)
    TWILIO_ACCOUNT_SID=ACtest TWILIO_AUTH_TOKEN=test uv run bot.py -t twilio
    # terminal 2, in server/
    uv run caller.py [--persona evals/interview_e2e.yaml]
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv
from loguru import logger
from pipecat.frames.frames import TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.serializers.twilio import TwilioFrameSerializer
from pipecat.services.baseten.llm import BasetenLLMService
from pipecat.services.elevenlabs.dialogue.tts import ElevenLabsDialogueTTSService
from pipecat.services.google.gemini_live.stt import GeminiSTTService
from pipecat.transcriptions.language import Language
from pipecat.transports.websocket.client import WebsocketClientParams, WebsocketClientTransport
from pipecat.workers.runner import WorkerRunner

load_dotenv()

STREAM_SID = "MZtest"
CALL_SID = "CAtest"
CALLER_VOICE = "XrExE9yKIg1WjnnlVkGX"  # Matilda, a stock voice; the bot uses Sarah
MAX_IDLE_NUDGES = 2  # the idle timer restarts after each nudge: cap it or it loops


def system_instruction(persona_file: Path) -> str:
    scenario = yaml.safe_load(persona_file.read_text(encoding="utf-8"))
    return (
        "You are on a phone call, playing this person:\n"
        f"{scenario['persona']}\n"
        f"Your goal: {scenario['goal']}\n"
        "Your replies are spoken aloud: no emojis, lists, stage directions or "
        "formatting, just what the person would say. Keep each reply short."
    )


async def run_caller(uri: str, instruction: str):
    transport = WebsocketClientTransport(
        uri=uri,
        params=WebsocketClientParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            add_wav_header=False,
            serializer=TwilioFrameSerializer(
                stream_sid=STREAM_SID, call_sid=CALL_SID, params=TwilioFrameSerializer.InputParams(auto_hang_up=False)
            ),
        ),
    )

    stt = GeminiSTTService(
        api_key=os.environ["GOOGLE_API_KEY"],
        settings=GeminiSTTService.Settings(
            model="gemini-transcribe-live-1", languages=[Language.LN, Language.FR]
        ),
    )
    tts = ElevenLabsDialogueTTSService(
        api_key=os.environ["ELEVENLABS_API_KEY"],
        settings=ElevenLabsDialogueTTSService.Settings(voice=CALLER_VOICE, model="eleven_v4_turbo"),
    )
    llm = BasetenLLMService(
        api_key=os.environ["BASETEN_API_KEY"],
        settings=BasetenLLMService.Settings(
            model=os.getenv("BASETEN_MODEL") or "deepseek-ai/DeepSeek-V4-Flash-0731",
            system_instruction=instruction,
            # With thinking on, a confusing turn burned 1-2k reasoning tokens and the
            # bot's 8 s silence re-prompt cut the caller off before it spoke.
            extra={"reasoning_effort": "none"},
        ),
    )

    # A long idle timeout: the bot's own silence re-prompt (8 s) should be what
    # handles a quiet line, not the caller nudging it.
    context = LLMContext()
    pair = LLMContextAggregatorPair(context, user_params=LLMUserAggregatorParams(user_idle_timeout=15))

    idle_nudges = 0

    @pair.user().event_handler("on_user_turn_started")
    async def on_user_turn_started(_aggregator, _strategy):
        nonlocal idle_nudges
        idle_nudges = 0

    @pair.user().event_handler("on_user_turn_idle")
    async def on_user_turn_idle(_aggregator):
        nonlocal idle_nudges
        if idle_nudges >= MAX_IDLE_NUDGES:
            return
        idle_nudges += 1
        await tts.queue_frame(TTSSpeakFrame("Allo? Ozali wana?", append_to_context=True))

    @transport.event_handler("on_connected")
    async def on_connected(transport, *_):
        # The Twilio handshake the bot's runner expects before audio.
        for msg in (
            {"event": "connected", "protocol": "Call", "version": "1.0.0"},
            {
                "event": "start",
                "sequenceNumber": "1",
                "start": {
                    "accountSid": "ACtest",
                    "streamSid": STREAM_SID,
                    "callSid": CALL_SID,
                    "tracks": ["inbound", "outbound"],
                    "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1},
                },
                "streamSid": STREAM_SID,
            },
        ):
            await transport._session.send(json.dumps(msg))
        logger.info("Connected; Twilio handshake sent")
        await tts.queue_frame(TTSSpeakFrame("Allo?", append_to_context=True))

    @transport.event_handler("on_disconnected")
    async def on_disconnected(*_):
        logger.info("Bot hung up")
        await runner.cancel()

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            pair.user(),
            llm,
            tts,
            transport.output(),
            pair.assistant(),
        ]
    )
    worker = PipelineWorker(pipeline)
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    try:
        await asyncio.wait_for(runner.run(), timeout=600)
    except TimeoutError:
        logger.info("Call hit the 10 min cap")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LLM caller for an end-to-end audio test.")
    parser.add_argument("--url", default="ws://localhost:7860/ws")
    parser.add_argument("--persona", type=Path, default=Path(__file__).parent / "evals" / "interview_e2e.yaml")
    args = parser.parse_args()
    asyncio.run(run_caller(args.url, system_instruction(args.persona)))
