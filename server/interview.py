"""The interview as a Pipecat Flows state machine, built from interview.yaml.

Design: docs/conversation-states.md. Fixed lines are pushed as an LLM response
(see `say`), so they are spoken, land in the LLM context, and reach text-mode
evals as `llm_response`. The LLM only follows up and records answers; consent,
age and skip_if are decided here.
"""

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import yaml
from pipecat.flows import ActionConfig, FlowManager, FlowsFunctionSchema, NodeConfig
from pipecat.frames.frames import (
    Frame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVISendTextFrame

HERE = Path(__file__).parent
SCRIPT = yaml.safe_load((HERE / "interview.yaml").read_text(encoding="utf-8"))
QUESTIONS = SCRIPT["questions"]
END_NODES = ("closing", "not_eligible")

ROLE = """You are Amani, a computer program running a short, anonymous phone survey about vaccines with people in Kinshasa.
You are a neutral researcher, not a health worker. Never recommend or discourage vaccination, never correct or argue with what the respondent believes (everything they say is data, even if it is wrong), and never make medical claims. If they ask for medical advice or your opinion, say you are not a doctor, suggest they ask at a centre de santé, and go back to the question.
Speak Lingala. Keep the French words the respondent uses; switch fully to French only if they do.
If the respondent wants to stop, call end_interview straight away, without trying to keep them.
Your responses will be spoken aloud, so avoid emojis, bullet points, or other formatting that can't be spoken. Keep each reply short and ask one question at a time."""

CONSENT_TASK = """Your last message introduced the survey and asked the respondent to agree to take part.
Call record_consent as soon as they clearly agree or refuse, quoting their words. If they ask who you are or about the survey, answer using only what your introduction said, then ask again whether they agree. If their answer is unclear, ask once more; if it is still unclear, record that they did not consent."""

AGE_TASK = """Your last message asked the respondent's age.
Call record_age with what they said: their age, or their date or year of birth. Never mention an age limit. If they give neither, gently ask again for an approximate age or their year of birth."""

QUESTION_TASK = """You just asked: "{text}"
What we want to learn: {goal}
You may follow up on: {probes}
Ask at most {max_follow_ups} follow-up questions, one at a time, using the respondent's own words. Never suggest an answer. When the goal is met, the respondent has nothing more to add, or you hit the limit, call record_answer without saying anything else.
If asked to repeat the question, repeat it exactly as quoted above.
Themes you can tag:
{themes}"""


def say(text: str) -> list[Frame]:
    """A fixed line, framed as an LLM response: TTS speaks it, the assistant
    aggregator adds it to the context, and RTVI reports it as LLM text."""
    return [LLMFullResponseStartFrame(), LLMTextFrame(text), LLMFullResponseEndFrame()]


async def _say(action: dict, flow_manager: FlowManager):
    await flow_manager.worker.queue_frames(say(action["text"]))


async def _spoken(action: dict, flow_manager: FlowManager):
    pass


def speak(text: str) -> list[ActionConfig]:
    """Pre-actions that say a fixed line, then wait until it is in the context, so
    the node's task message comes after it."""
    return [
        {"type": "say", "handler": _say, "text": text},
        # A function action runs once all frames before it have left the pipeline.
        {"type": "function", "handler": _spoken},
    ]


def developer(content: str) -> dict:
    return {"role": "developer", "content": content}


class CallRecord:
    """One text file per call, one line per event, appended as it happens."""

    def __init__(self, call_id: str, transport: str):
        (HERE / "calls").mkdir(exist_ok=True)
        self.path = HERE / "calls" / f"{datetime.now(UTC):%Y%m%d_%H%M%S}_{call_id}.txt"
        self.latencies: list[float] = []  # seconds, user stopped -> bot started speaking
        self.outcome = "disconnected"  # until the interview reaches an end
        self.append_line("call_start", f"call_id={call_id} transport={transport}")

    def append_line(self, kind: str, content: str):
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        text = " ".join(content.split())  # newlines inside text become spaces
        with self.path.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp} {kind}] {text}\n")

    def end(self):
        """Last line, once the call is over. A file without it means the process crashed."""
        outcome = self.outcome
        ms = sorted(round(s * 1000) for s in self.latencies)

        def pct(q: float):
            return ms[int(q * (len(ms) - 1))] if ms else "null"

        self.append_line("call_end", f"outcome={outcome} p50_ms={pct(0.5)} p95_ms={pct(0.95)}")


def record(flow_manager: FlowManager) -> CallRecord:
    return flow_manager.state["record"]


def quote(text: str | None) -> str:
    return json.dumps(text, ensure_ascii=False)


class LLMGate(FrameProcessor):
    """Drops LLM runs while no node needs the LLM: before the greeting, so the
    respondent's first "Allo?" gets no reply, and in the closing nodes."""

    def __init__(self, current_node):
        super().__init__()
        self._current_node = current_node

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame) and self._current_node() in (None, *END_NODES):
            return
        await self.push_frame(frame, direction)


class TypedTurnObserver(BaseObserver):
    """Fires `on_typed_turn(text)` for a typed user turn (RTVI send-text, as text-mode
    evals send), which skips the user turn events."""

    def __init__(self):
        super().__init__()
        self._last_id = None
        self._register_event_handler("on_typed_turn")

    async def on_push_frame(self, data: FramePushed):
        frame = data.frame
        if isinstance(frame, RTVISendTextFrame) and frame.id != self._last_id:
            self._last_id = frame.id
            await self._call_event_handler("on_typed_turn", frame.text)


def age_in_years(age: int | None, date_of_birth: str | None, today: date) -> int | None:
    """The age said, or computed from a YYYY-MM-DD or YYYY date of birth."""
    if age is not None:
        return age
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2})-(\d{1,2}))?", (date_of_birth or "").strip())
    if not m:
        return None
    year = int(m[1])
    if not m[2]:
        # ponytail: year only, so take the lower of the two possible ages; an 18-year-old
        # whose birthday has passed is turned away. Ask for the age instead if that bites.
        return today.year - year - 1
    try:
        born = date(year, int(m[2]), int(m[3]))
    except ValueError:
        return None
    return today.year - year - ((today.month, today.day) < (born.month, born.day))


def closing_node(outcome: str) -> NodeConfig:
    """completed / stopped_early -> closing, declined / under_age -> not_eligible."""
    return {
        "name": "not_eligible" if outcome in ("declined", "under_age") else "closing",
        "pre_actions": speak(SCRIPT["closing"][outcome]),
        "task_messages": [],
        # LLMGate drops the run; responding immediately makes the end run at once
        # instead of waiting for the bot to stop speaking (which text mode never does).
        "respond_immediately": True,
        "post_actions": [{"type": "end_conversation"}],
    }


async def end_interview(flow_manager: FlowManager, reason: str):
    """End the interview early because the respondent wants to stop. Answers so far are kept.

    Args:
        reason: Why they want to stop, in a few English words.
    """
    record(flow_manager).append_line("end_interview", f"reason={quote(reason)}")
    record(flow_manager).outcome = "stopped_early"
    return {"status": "ended"}, closing_node("stopped_early")


def next_question_node(index: int, flow_manager: FlowManager) -> NodeConfig:
    """The first question from `index` on that skip_if doesn't skip, else closing."""
    themes = flow_manager.state.setdefault("themes", {})
    for q in QUESTIONS[index:]:
        skip = q.get("skip_if")
        if skip and skip["theme"] in themes.get(skip["question"], []):
            record(flow_manager).append_line(
                f"skipped {q['id']}", f"skip_if={skip['question']}.{skip['theme']}"
            )
            continue
        return question_node(QUESTIONS.index(q))
    record(flow_manager).outcome = "completed"
    return closing_node("completed")


def question_node(index: int) -> NodeConfig:
    q = QUESTIONS[index]

    async def record_answer(args: dict, flow_manager: FlowManager):
        flow_manager.state["themes"][q["id"]] = args["themes"]
        record(flow_manager).append_line(
            f"answer {q['id']}",
            f"themes={','.join(args['themes'])} summary={quote(args['summary'])}",
        )
        return {"status": "recorded"}, next_question_node(index + 1, flow_manager)

    task = QUESTION_TASK.format(
        text=q["text"],
        goal=q["goal"],
        probes="; ".join(q["probes"]) or "nothing; record the answer straight away",
        max_follow_ups=q["max_follow_ups"],
        themes="\n".join(f"- {code}: {desc}" for code, desc in q["themes"].items()),
    )
    return {
        "name": f"question_{q['id']}",
        "pre_actions": speak(q["text"]),
        "task_messages": [developer(task)],
        "functions": [
            FlowsFunctionSchema(
                name="record_answer",
                description="Record the respondent's answer to the current question, once you have finished following up.",
                properties={
                    "summary": {
                        "type": "string",
                        "description": "A short English summary of what they said, faithful to their views. Describe any 'other' theme here.",
                    },
                    "themes": {
                        "type": "array",
                        "items": {"type": "string", "enum": list(q["themes"])},
                        "description": "Every theme that fits the answer.",
                    },
                },
                required=["summary", "themes"],
                handler=record_answer,
            ),
            end_interview,
        ],
        "respond_immediately": False,
    }


async def record_age(
    flow_manager: FlowManager, age: int | None = None, date_of_birth: str | None = None
):
    """Record the respondent's age as they said it. Leave out what they didn't say.

    Args:
        age: Their age in years, if they said it.
        date_of_birth: Their date of birth as YYYY-MM-DD, or their year of birth as YYYY, if they said it.
    """
    years = age_in_years(age, date_of_birth, date.today())
    if years is None:
        return {"status": "error", "error": "No usable age. Ask again."}, None
    eligible = years >= SCRIPT["min_age"]
    record(flow_manager).append_line(
        "age",
        f"age={years} date_of_birth={date_of_birth or 'null'} eligible={str(eligible).lower()}",
    )
    if not eligible:
        record(flow_manager).outcome = "under_age"
        return {"status": "recorded"}, closing_node("under_age")
    return {"status": "recorded"}, next_question_node(0, flow_manager)


def age_node() -> NodeConfig:
    return {
        "name": "age",
        "pre_actions": speak(SCRIPT["age_question"]),
        "task_messages": [developer(AGE_TASK)],
        "functions": [record_age, end_interview],
        "respond_immediately": False,
    }


async def record_consent(flow_manager: FlowManager, consented: bool, consent_quote: str):
    """Record whether the respondent agreed to take part.

    Args:
        consented: True only if they clearly agreed.
        consent_quote: Their answer, word for word.
    """
    record(flow_manager).append_line(
        "consent", f"consented={str(consented).lower()} quote={quote(consent_quote)}"
    )
    if not consented:
        record(flow_manager).outcome = "declined"
        return {"status": "recorded"}, closing_node("declined")
    return {"status": "recorded"}, age_node()


def consent_node() -> NodeConfig:
    return {
        "name": "consent",
        "role_message": ROLE,
        "pre_actions": speak(f"{SCRIPT['greeting']} {SCRIPT['consent']}"),
        "task_messages": [developer(CONSENT_TASK)],
        "functions": [record_consent],
        "respond_immediately": False,
    }


if __name__ == "__main__":
    # Self-check: age arithmetic, and that the script's skip_if names real questions and themes.
    today = date(2026, 12, 20)
    assert age_in_years(34, None, today) == 34
    assert age_in_years(None, "1985", today) == 40
    assert age_in_years(None, "2008-12-20", today) == 18
    assert age_in_years(None, "2008-12-21", today) == 17
    assert age_in_years(None, "2008-13-01", today) is None
    assert age_in_years(None, "long ago", today) is None
    ids = [q["id"] for q in QUESTIONS]
    for i, q in enumerate(QUESTIONS):
        if skip := q.get("skip_if"):
            assert ids.index(skip["question"]) < i, q["id"]
            assert skip["theme"] in QUESTIONS[ids.index(skip["question"])]["themes"], q["id"]
    print("ok")
