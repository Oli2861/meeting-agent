"""
Labelled meeting conversations for optimizing the DspyMeetingAgent prompt, loaded from data/meeting_conversations.json.

Each conversation ends where a turn ended; the label says whether the bot should speak now.
The bot is proactive: it speaks when
- it is addressed (by name, also misheard by Whisper, or a follow-up to its own answer)
- a question to the group stays unanswered and the meeting or general knowledge answers it
- a fact contradicts what was said earlier in the meeting
- the group asks for an overview, or wraps up without naming its to-dos
and stays silent otherwise.
"""

import random
from pathlib import Path
from typing import List, Literal, Optional, Tuple
from uuid import uuid4

import dspy
from pydantic import BaseModel, TypeAdapter, model_validator

from domain.Message import Message

DATASET = Path(__file__).parents[2] / "data" / "meeting_conversations.json"


class Line(BaseModel):
    role: Literal["user", "assistant"]
    speaker: Optional[str] = None  # None for the bot's own lines
    text: str

    @model_validator(mode="after")
    def speaker_matches_role(self) -> "Line":
        if (self.role == "user") != (self.speaker is not None):
            raise ValueError("user lines need a speaker, the bot's lines have none")
        return self


class Conversation(BaseModel):
    id: str
    category: str
    should_speak: bool
    reason: str
    language: Literal["de", "en"] = "de"
    # each entry lists alternative spellings; the answer must contain one of them
    must_mention: List[List[str]] = []
    # the meeting does not contain the answer: the bot must say so instead of guessing
    unknown_to_bot: bool = False
    lines: List[Line]

    @model_validator(mode="after")
    def labels_are_consistent(self) -> "Conversation":
        if not self.lines or self.lines[-1].role != "user":
            raise ValueError("a conversation ends with a person's turn")
        if self.must_mention and not self.should_speak:
            raise ValueError("only conversations where the bot speaks list facts")
        if self.unknown_to_bot and (not self.should_speak or self.must_mention):
            raise ValueError("unknown_to_bot needs should_speak and no facts to mention")
        return self

    def segments(self) -> List[str]:
        """Lines in the format DspyMeetingAgent sends to the LM."""
        session = uuid4()
        return [
            str(Message(session_id=session, **line.model_dump())) for line in self.lines
        ]


def load(path: Path = DATASET) -> List[Conversation]:
    conversations = TypeAdapter(List[Conversation]).validate_json(path.read_bytes())
    ids = [c.id for c in conversations]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate conversation ids in {path}")
    return conversations


def examples(path: Path = DATASET) -> List[dspy.Example]:
    """Conversations as dspy.Examples; the metric reads the labels from example.conversation."""
    return [
        dspy.Example(transcription_segments=c.segments(), conversation=c).with_inputs(
            "transcription_segments"
        )
        for c in load(path)
    ]


def split(
    val_share: float = 0.2, test_share: float = 0.2, seed: int = 42, path: Path = DATASET
) -> Tuple[List[dspy.Example], List[dspy.Example], List[dspy.Example]]:
    """
    Train, validation and test sets, split per category so each set sees every kind of case.
    GEPA picks its prompt by the validation set; only the test set says how good the prompt is.
    Small categories keep at least one example in train.
    """
    rng = random.Random(seed)
    by_category: dict[str, List[dspy.Example]] = {}
    for e in examples(path):
        by_category.setdefault(e.conversation.category, []).append(e)
    train, val, test = [], [], []
    for group in by_category.values():
        rng.shuffle(group)
        n_val = round(len(group) * val_share)
        n_test = min(round(len(group) * test_share), len(group) - n_val - 1)
        val += group[:n_val]
        test += group[n_val : n_val + n_test]
        train += group[n_val + n_test :]
    return train, val, test
