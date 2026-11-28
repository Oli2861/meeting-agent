import asyncio
import logging
import os
from typing import List, Optional

import dspy

from domain.Message import Message
from domain.TranscriptionSegment import TranscriptSegment
from service.Agent import MeetingAgent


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
    def __init__(self) -> None:
        self.model = "openai/gpt-5-nano"
        self.decision_agent = dspy.Predict(SpeakDecision)
        self.answer_agent = dspy.Predict(Answer)
        self.response_agent = dspy.Predict(Response)
        self.lm = dspy.LM(
            self.model, api_key=os.environ["OPENAI_API_KEY"], reasoning_effort="minimal"
        )
        self.prob_threshold: float = 0.6

    async def should_speak(self, messages: List[Message]) -> bool:
        input = [str(s) for s in messages]

        with dspy.context(lm=self.lm):
            prediction = await self.decision_agent.acall(transcription_segments=input)
            logging.info(
                "DspyMeetingAgent.should_speak: predicted %s for %s",
                str(prediction),
                str(input),
            )
            result = prediction.should_speak_prob
            if not isinstance(result, float):
                raise ValueError(
                    f"Expected float result; got: {type(result)} - {result}"
                )
            return result > self.prob_threshold

    async def text_response(self, messages: List[Message]) -> Optional[str]:
        should_speak = self.should_speak(messages)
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
            should_speak_prob = prediction.should_speak_prob
            if not isinstance(should_speak_prob, float):
                raise ValueError(
                    f"Expected float result; got: {type(should_speak_prob)} - {should_speak_prob}"
                )
            if should_speak_prob < self.prob_threshold:
                return None

            result = prediction.answer
            if not isinstance(result, str):
                raise ValueError(f"Expected str result; got: {type(result)} - {result}")
            return result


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
