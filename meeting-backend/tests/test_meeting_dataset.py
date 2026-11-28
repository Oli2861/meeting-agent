import json

import dspy
import pytest
from pydantic import ValidationError

from training.meeting_dataset import Conversation, examples, load, split
from training.metric import metric


def by_id(id: str) -> dspy.Example:
    return next(e for e in examples() if e.conversation.id == id)


def conversation(**changes) -> dict:
    data = {
        "id": "x",
        "category": "addressed",
        "should_speak": True,
        "reason": "r",
        "lines": [{"role": "user", "speaker": "Anna", "text": "Meeting Bot, hallo?"}],
    }
    return data | changes


def test_dataset_loads():
    assert len(load()) > 50


def test_bot_lines_use_the_assistant_role():
    segments = by_id("follow-up-detail").transcription_segments
    assert (
        segments[1]
        == "role: assistant: speaker: None text: Der Release ist am Donnerstag, den zwölften."
    )


def test_conversation_must_end_with_a_person():
    lines = [
        {"role": "user", "speaker": "Anna", "text": "Hi"},
        {"role": "assistant", "text": "Hallo!"},
    ]
    with pytest.raises(ValidationError, match="ends with a person"):
        Conversation.model_validate(conversation(lines=lines))


def test_user_lines_need_a_speaker():
    with pytest.raises(ValidationError, match="need a speaker"):
        Conversation.model_validate(
            conversation(lines=[{"role": "user", "text": "Hi"}])
        )


def test_silent_conversations_list_no_facts():
    with pytest.raises(ValidationError, match="list facts"):
        Conversation.model_validate(
            conversation(should_speak=False, must_mention=[["x"]])
        )


def test_duplicate_ids_are_rejected(tmp_path):
    path = tmp_path / "dataset.json"
    path.write_text(json.dumps([conversation(), conversation()]))
    with pytest.raises(ValueError, match="duplicate"):
        load(path)


def test_split_keeps_every_category_in_train_and_has_no_overlap():
    train, val, test = split()
    ids = [{e.conversation.id for e in part} for part in (train, val, test)]
    assert {e.conversation.category for e in train} == {c.category for c in load()}
    assert not ids[0] & ids[1] and not ids[0] & ids[2] and not ids[1] & ids[2]
    assert sum(map(len, ids)) == len(load())


def test_unknown_to_bot_needs_a_speak_case_without_facts():
    with pytest.raises(ValidationError, match="unknown_to_bot"):
        Conversation.model_validate(conversation(unknown_to_bot=True, must_mention=[["x"]]))


def test_metric_punishes_guessing_what_the_meeting_never_said():
    guess = dspy.Prediction(should_speak_prob=0.9, answer="Das Budget liegt bei 50.000 Euro.")
    result = metric(by_id("unknown-budget"), guess)
    assert result.score == pytest.approx(0.7)
    assert "instead of guessing" in result.feedback


def test_metric_rewards_saying_it_was_not_mentioned():
    honest = dspy.Prediction(should_speak_prob=0.9, answer="Das Budget wurde im Meeting nicht genannt.")
    assert metric(by_id("unknown-budget"), honest).score == 1.0


def test_metric_scores_silence_when_silence_is_right():
    result = metric(
        by_id("discussion-tests"), dspy.Prediction(should_speak_prob=0.1, answer=None)
    )
    assert result.score == 1.0


def test_metric_punishes_speaking_into_a_discussion():
    result = metric(
        by_id("discussion-tests"),
        dspy.Prediction(should_speak_prob=0.9, answer="Gern helfe ich!"),
    )
    assert result.score == 0.0
    assert "stayed silent" in result.feedback


def test_metric_punishes_missing_an_address():
    result = metric(
        by_id("addressed-sun"), dspy.Prediction(should_speak_prob=0.2, answer=None)
    )
    assert result.score == 0.0


def test_metric_gives_full_score_for_a_good_answer():
    pred = dspy.Prediction(
        should_speak_prob=0.9,
        answer="Die Sonne ist ein Stern im Zentrum unseres Sonnensystems.",
    )
    assert metric(by_id("addressed-sun"), pred).score == 1.0


def test_metric_names_missing_facts_and_wrong_language():
    pred = dspy.Prediction(
        should_speak_prob=0.9, answer="The sun is very hot and it is in the sky."
    )
    result = metric(by_id("addressed-sun"), pred)
    assert result.score == pytest.approx(0.6)
    assert "Stern" in result.feedback
    assert "(de)" in result.feedback


def test_unparsable_probability_counts_as_silent():
    result = metric(
        by_id("addressed-sun"),
        dspy.Prediction(should_speak_prob="high", answer="Hallo"),
    )
    assert result.score == 0.0
