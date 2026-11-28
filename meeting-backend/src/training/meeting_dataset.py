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
    lines: List[Line]

    @model_validator(mode="after")
    def labels_are_consistent(self) -> "Conversation":
        if not self.lines or self.lines[-1].role != "user":
            raise ValueError("a conversation ends with a person's turn")
        if self.must_mention and not self.should_speak:
            raise ValueError("only conversations where the bot speaks list facts")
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
    dev_share: float = 0.3, seed: int = 0, path: Path = DATASET
) -> Tuple[List[dspy.Example], List[dspy.Example]]:
    """Train and dev sets, split per category so both contain every kind of case."""
    rng = random.Random(seed)
    by_category: dict[str, List[dspy.Example]] = {}
    for e in examples(path):
        by_category.setdefault(e.conversation.category, []).append(e)
    train, dev = [], []
    for group in by_category.values():
        rng.shuffle(group)
        n_dev = round(len(group) * dev_share)
        dev += group[:n_dev]
        train += group[n_dev:]
    return train, dev
