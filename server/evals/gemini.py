"""Gemini as the eval judge and simulated caller.

ponytail: Ollama's default gemma4:12b is weak in Lingala, and Gemini is already
this project's provider. Same GOOGLE_API_KEY as the bot, so heavy suites can
throttle each other; give the evals their own key if that bites.

The `pipecat` command doesn't put the working directory on sys.path, so run
evals from server/ with PYTHONPATH=. for `evals.gemini.llm` to import:

    PYTHONPATH=. uv run pipecat eval run evals/interview_scripted.yaml -v   # bash
    $env:PYTHONPATH="."; uv run pipecat eval run evals/interview_scripted.yaml -v   # PowerShell
"""

import os

from dotenv import load_dotenv


def llm(config):
    """OpenAI-compatible Gemini service, as `judge.eval` / `simulator` factories require."""
    from pipecat.services.openai.llm import OpenAILLMService

    load_dotenv()  # walks up to the repo-root .env
    return OpenAILLMService(
        api_key=os.environ["GOOGLE_API_KEY"],
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        settings=OpenAILLMService.Settings(
            model=config["model"],
            # Full thinking took ~27 s per verdict; minimal ~11 s, same verdicts in smoke tests.
            extra=config.get("extra") or {"reasoning_effort": "minimal"},
        ),
    )
