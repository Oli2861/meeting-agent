import asyncio
import logging
import os
from pathlib import Path
from typing import List, Literal, Optional

import dspy

from domain.Message import Message
from domain.TranscriptionSegment import TranscriptSegment
from service.Agent import MeetingAgent

AGENT_DATA_DIR = Path(__file__).parents[2] / "data"
SPEAK_THRESHOLD = 0.5


def _parse_prob(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Expected numeric probability; got: {type(value)} - {value}")
    return float(value)


def ollama_api_base() -> str:
    """DSPy talks to Ollama's OpenAI-compatible API, which lives under /v1."""
    return os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/") + "/v1"


def optimized_prompt_path(model: str) -> Path:
    """Optimized prompt for one model; a prompt tuned for one model can be worse for another."""
    return (
        AGENT_DATA_DIR
        / f"optimized_agent.{model.replace('/', '_').replace(':', '_')}.json"
    )


class SpeakDecision(dspy.Signature):
    transcription_segments: List[str] = dspy.InputField(
        desc="The audio transcription to this point"
    )
    should_speak_prob: float = dspy.OutputField(
        desc="Whether it makes sense to answer to the user right now. [0, 1]"
    )
    rationale: str = dspy.OutputField(
        desc="Description on why we answer / not answer right now."
    )


class Answer(dspy.Signature):
    transcription_segments: List[str] = dspy.InputField(
        desc="The audio transcription to this point"
    )
    answer: str = dspy.OutputField(
        desc="Natural language answer to the user(s) which will be spoken in the meeting with TTS."
    )


class Response(dspy.Signature):
    """You are the Meeting Bot in a live meeting. Decide whether to speak now, and if so, what to say.

    Speak when:
    - someone greets the meeting or the bot (e.g. "Hallo", "Hi", "Guten Morgen"); reply with a brief friendly greeting
    - you are addressed: by name ("Meeting Bot", "Meeting Agent", "Agent", also misheard, e.g. "Meeting Bott", "Meeting again"), or by a follow-up right after your own answer
    - a question to the group stays unanswered and the meeting or general knowledge answers it
    - a statement contradicts a fact agreed earlier in the meeting
    - somebody asks where things stand, or the meeting ends without anybody listing the agreed to-dos;
      then summarise the decisions and to-dos, even though others said them before
    Stay silent when people talk among themselves, a question goes to a specific person or was already
    answered, you are only mentioned, the turn is unfinished or noise, a decision is deliberately changed,
    a speaker corrects themselves, or you were asked to be quiet.

    Answer in German by default (or in the language you were addressed in), in at most a few short spoken sentences.
    Use only what was said in the meeting or well-known facts. If the meeting does not contain the answer,
    say so instead of guessing."""

    transcription_segments: List[str] = dspy.InputField(
        desc="The audio transcription to this point"
    )
    should_speak_prob: float = dspy.OutputField(
        desc="Whether it makes sense to answer to the user right now. [0, 1]"
    )
    answer: Optional[str] = dspy.OutputField(
        desc="Natural language answer to the user(s) which will be spoken in the meeting with TTS."
    )


class DspyMeetingAgent(MeetingAgent):
    def __init__(
        self,
        model: Literal[
            "openai/gpt-5-nano", "ollama_chat/qwen3:30b-a3b-instruct-2507-q4_K_M"
        ] = "ollama_chat/qwen3:30b-a3b-instruct-2507-q4_K_M",
    ) -> None:
        self.model = model
        self.decision_agent = dspy.Predict(SpeakDecision)
        self.answer_agent = dspy.Predict(Answer)
        self.response_agent = dspy.Predict(Response)

        prompt_path = optimized_prompt_path(model)
        if prompt_path.is_file():
            self.response_agent.load(prompt_path)
            logging.info("Loaded optimized prompt state from %s", prompt_path)

        self.prob_threshold: float = SPEAK_THRESHOLD
        is_local_model = model.startswith("ollama")
        if is_local_model:
            self.lm = dspy.LM(
                self.model,
                api_base=ollama_api_base(),
            )
            logging.info("Using local model %s", model)
        else:
            self.lm = dspy.LM(
                self.model,
                api_key=os.environ["OPENAI_API_KEY"],
                reasoning_effort="minimal",
            )
            logging.info("Using hosted model %s", model)

    async def should_speak(self, messages: List[Message]) -> bool:
        input = [str(s) for s in messages]

        with dspy.context(lm=self.lm):
            prediction = await self.decision_agent.acall(transcription_segments=input)
            logging.info(
                "DspyMeetingAgent.should_speak: predicted %s for %s",
                str(prediction),
                str(input),
            )
            result = _parse_prob(prediction.should_speak_prob)
            return result >= self.prob_threshold

    async def text_response(self, messages: List[Message]) -> Optional[str]:
        should_speak = await self.should_speak(messages)
        if not should_speak:
            return None
        transcripts_str = [str(s) for s in messages]

        with dspy.context(lm=self.lm):
            prediction = await self.answer_agent.acall(
                transcription_segments=transcripts_str
            )
            logging.info(
                "DspyMeetingAgent.text_response: predicted %s for %s",
                str(prediction),
                str(transcripts_str),
            )
            result = prediction.answer
            if not isinstance(result, str):
                raise ValueError(f"Expected str result; got: {type(result)} - {result}")
            return result

    async def __call__(self, messages: List[Message]) -> Optional[str]:

        transcripts_str = [str(s) for s in messages]
        with dspy.context(lm=self.lm):
            prediction = await self.response_agent.acall(
                transcription_segments=transcripts_str
            )
            logging.info(
                "DspyMeetingAgent.__call__: predicted %s for %s",
                str(prediction),
                str(transcripts_str),
            )
            should_speak_prob = _parse_prob(prediction.should_speak_prob)
            if should_speak_prob < self.prob_threshold:
                return None

            result = prediction.answer
            if result is None:
                logging.warning(
                    "DspyMeetingAgent.__call__: should_speak_prob=%.2f but answer is None",
                    should_speak_prob,
                )
                return None
            if not isinstance(result, str):
                raise ValueError(f"Expected str result; got: {type(result)} - {result}")
            result = result.strip()
            return result or None


async def test_should_speak():
    from uuid import uuid4

    session_id = uuid4()

    def segment(
        start_s: float, end_s: float, speaker: str, text: str
    ) -> TranscriptSegment:
        return TranscriptSegment(
            session_id=session_id,
            start=int(start_s * 16000),
            end=int(end_s * 16000),
            speaker=speaker,
            text=text,
        )

    examples = {
        "bot is asked a question": [
            segment(
                0.0,
                4.2,
                "Anna",
                "Okay, let's go through the release plan for next week.",
            ),
            segment(
                4.8,
                9.1,
                "Ben",
                "The API changes are done, but the docs are still missing.",
            ),
            segment(
                9.6,
                12.3,
                "Anna",
                "Meeting Bot, can you summarise what we decided so far?",
            ),
        ],
        "people talk among themselves": [
            segment(0.0, 3.5, "Anna", "Did you see the test results from yesterday?"),
            segment(
                4.0,
                7.8,
                "Ben",
                "Yes, two tests failed on the Linux runner, I'm looking into it.",
            ),
            segment(8.2, 9.0, "Anna", "Great, thanks."),
        ],
    }

    agent = DspyMeetingAgent()
    for name, segments in examples.items():
        result = await agent.should_speak(segments)
        print(result)


if __name__ == "__main__":
    logging.getLogger(__name__)
    logging.basicConfig(level=logging.INFO)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(test_should_speak())
    loop.close()
