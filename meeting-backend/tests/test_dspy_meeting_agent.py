import asyncio
from uuid import uuid4

import pytest
from dspy.utils.dummies import DummyLM

from adapters.DspyMeetingAgent import DspyMeetingAgent, optimized_prompt_path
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


def test_loads_the_optimized_prompt_of_its_own_model(monkeypatch, tmp_path):
    monkeypatch.setattr("adapters.DspyMeetingAgent.AGENT_DATA_DIR", tmp_path)
    optimized = DspyMeetingAgent("openai/gpt-5-nano").response_agent
    optimized.signature = optimized.signature.with_instructions("Speak only when addressed.")
    optimized.save(optimized_prompt_path("openai/gpt-5-nano"))

    assert DspyMeetingAgent("openai/gpt-5-nano").response_agent.signature.instructions == "Speak only when addressed."
    other = DspyMeetingAgent("ollama_chat/qwen3:30b-a3b-instruct-2507-q4_K_M")
    assert other.response_agent.signature.instructions != "Speak only when addressed."
