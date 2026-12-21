"""Code-only checks: age arithmetic, reply counting, the re-ask cap, and the script's skip_if."""

from datetime import date

from interview import (
    QUESTIONS,
    age_in_years,
    developer,
    question_task,
    record_now,
    replies_since,
)

TODAY = date(2026, 12, 20)


def test_age_in_years():
    assert age_in_years(34, None, TODAY) == 34
    assert age_in_years(None, "1985", TODAY) == 40  # year only: the lower age
    assert age_in_years(None, "2008-12-20", TODAY) == 18
    assert age_in_years(None, "2008-12-21", TODAY) == 17
    assert age_in_years(None, "2008-13-01", TODAY) is None
    assert age_in_years(None, "long ago", TODAY) is None


def test_replies_since():
    q = "Q?"
    said = [developer(f'You just asked: "{q}"'), {"role": "user", "content": "a"}]
    assert replies_since(said, q) == 1
    # The spoken question may be missing and the bot may re-ask it; the count goes on.
    said += [{"role": "assistant", "content": f"Hm? {q}"}, {"role": "user", "content": "b"}]
    assert replies_since(said, q) == 2
    assert replies_since([{"role": "user", "content": "a"}], q) == 0


def test_record_now_swaps_task():
    q = QUESTIONS[0]
    ctx = [developer(question_task(q)), {"role": "assistant", "content": q["text"]}]
    record_now(ctx, q)
    assert ctx[0]["content"] == question_task(q, done=True)
    assert "once more" not in ctx[0]["content"]


def test_skip_if_names_earlier_question_and_real_theme():
    ids = [q["id"] for q in QUESTIONS]
    for i, q in enumerate(QUESTIONS):
        if skip := q.get("skip_if"):
            assert ids.index(skip["question"]) < i, q["id"]
            assert skip["theme"] in QUESTIONS[ids.index(skip["question"])]["themes"], q["id"]
