import asyncio
from uuid import uuid4

import pytest
from dspy.utils.dummies import DummyLM

from adapters.DspyMeetingAgent import DspyMeetingAgent
from domain.TranscriptionSegment import TranscriptSegment

SESSION = uuid4()
MEETING = [
    TranscriptSegment(session_id=SESSION, start=0, end=67200, speaker="Ben", text="The API changes are done."),
    TranscriptSegment(session_id=SESSION, start=76800, end=196800, speaker="Anna", text="Meeting Bot, can you summarise?"),
]


def agent_answering(*answers: dict) -> DspyMeetingAgent:
    """DspyMeetingAgent whose LM replies with the given output fields instead of calling OpenAI."""
    agent = DspyMeetingAgent()
    agent.lm = DummyLM(list(answers))
    return agent


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")


def prompt(agent: DspyMeetingAgent) -> str:
    return " ".join(m["content"] for m in agent.lm.history[-1]["messages"])


def test_answers_when_model_wants_to_speak():
    agent = agent_answering({"should_speak_prob": 0.9, "answer": "The API is done, the docs are missing."})
    assert asyncio.run(agent(MEETING)) == "The API is done, the docs are missing."


def test_stays_silent_below_threshold():
    agent = agent_answering({"should_speak_prob": 0.2, "answer": "Not my turn."})
    assert asyncio.run(agent(MEETING)) is None


def test_prompt_contains_speakers_and_text():
    agent = agent_answering({"should_speak_prob": 0.9, "answer": "Sure."})
    asyncio.run(agent(MEETING))
    text = prompt(agent)
    for segment in MEETING:
        assert segment.speaker in text
        assert segment.text in text


def test_one_model_call_per_turn():
    agent = agent_answering({"should_speak_prob": 0.9, "answer": "Sure."})
    asyncio.run(agent(MEETING))
    assert len(agent.lm.history) == 1
