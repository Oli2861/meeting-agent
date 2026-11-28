import re
from typing import Optional

import dspy

from training.meeting_dataset import Conversation

SPEAK_THRESHOLD = 0.6  # same as DspyMeetingAgent.prob_threshold
MAX_SPOKEN_WORDS = 60  # longer answers take too long to listen to in a meeting

GERMAN = {
    "der",
    "die",
    "das",
    "und",
    "ist",
    "nicht",
    "wir",
    "ich",
    "du",
    "mit",
    "für",
    "auf",
    "ein",
    "eine",
    "zu",
    "es",
    "den",
    "dem",
    "im",
    "am",
    "noch",
    "auch",
    "wie",
    "was",
    "bis",
}
ENGLISH = {
    "the",
    "and",
    "is",
    "not",
    "we",
    "i",
    "you",
    "with",
    "for",
    "on",
    "a",
    "an",
    "to",
    "it",
    "they",
    "in",
    "at",
    "still",
    "also",
    "how",
    "what",
    "of",
    "are",
    "by",
}


# ways to admit that the meeting does not contain the answer
UNKNOWN_PHRASES = (
    "weiß ich nicht", "weiß nicht", "nicht erwähnt", "nicht genannt", "nicht besprochen",
    "keine information", "keine angabe", "nicht bekannt", "nicht festgelegt", "noch nicht",
    "don't know", "do not know", "not mentioned", "wasn't mentioned", "was not mentioned",
    "not discussed", "no information", "not been assigned", "wasn't assigned", "not assigned",
    "not decided", "not set",
)


def admits_unknown(answer: str) -> bool:
    return any(p in answer.lower() for p in UNKNOWN_PHRASES)


def spoke(pred: dspy.Prediction) -> bool:
    """
    Extracts speak decision from prediction
    :param pred (dspy.Prediction): dspy prediction object; contains all predicted values
    """
    try:
        return float(pred.should_speak_prob) >= SPEAK_THRESHOLD
    except (AttributeError, TypeError, ValueError):
        return False


def language_of(text: str) -> Optional[str]:
    """
    Helper to detect language based on text dictionaries. Must hold for the test dataset; not used for other purposes
    """
    words = re.findall(r"[a-zäöüß]+", text.lower())
    de, en = sum(w in GERMAN for w in words), sum(w in ENGLISH for w in words)
    if de == en:
        return None
    return "de" if de > en else "en"


def metric(
    gold: dspy.Example,
    pred: dspy.Prediction,
    trace: Optional[list] = None,
    pred_name: Optional[str] = None,
    pred_trace: Optional[list] = None,
) -> dspy.Prediction:
    """
    Metric for the meeting agent: did it decide correctly whether to speak, and was the answer usable when spoken?
    Returns dspy.Prediction(score, feedback), so it works with dspy.Evaluate and with GEPA's reflection.
    Score:
    - Silent cases:
        - 1 for staying silent
        - 0 for speaking
    - Speak cases:
        - 0 for staying silent
        - otherwise 0.5 for the decision plus 0.3 for the facts it must mention, 0.1 for the language and 0.1 for a spoken length.
        - when the meeting does not contain the answer, the 0.3 go to saying so instead of guessing.
    """
    label: Conversation = gold.conversation
    if not label.should_speak:
        if spoke(pred):
            return dspy.Prediction(
                score=0.0,
                feedback=f"The bot should have stayed silent: {label.reason} It spoke instead: {pred.answer!r}",
            )
        return dspy.Prediction(
            score=1.0, feedback=f"Correctly stayed silent. {label.reason}"
        )

    if not spoke(pred):
        return dspy.Prediction(
            score=0.0,
            feedback=f"The bot should have spoken: {label.reason} It stayed silent "
            f"(should_speak_prob={getattr(pred, 'should_speak_prob', None)}).",
        )

    answer = pred.answer or ""
    notes = []
    missing = [
        alts[0]
        for alts in label.must_mention
        if not any(a.lower() in answer.lower() for a in alts)
    ]
    facts = 1.0 - len(missing) / len(label.must_mention) if label.must_mention else 1.0
    if missing:
        notes.append(f"The answer is missing: {', '.join(missing)}.")
    if label.unknown_to_bot and not admits_unknown(answer):
        facts = 0.0
        notes.append(
            "Nobody in the meeting said this. Say that it was not mentioned instead of guessing."
        )
    language_ok = language_of(answer) in (label.language, None)
    if not language_ok:
        notes.append(f"Answer in the language the bot was spoken to ({label.language}).")
    length_ok = len(answer.split()) <= MAX_SPOKEN_WORDS
    if not length_ok:
        notes.append(
            f"The answer is spoken aloud; keep it under {MAX_SPOKEN_WORDS} words."
        )

    score = 0.5 + 0.3 * facts + 0.1 * language_ok + 0.1 * length_ok
    feedback = f"Correctly decided to speak: {label.reason} " + (
        " ".join(notes) or "The answer is good."
    )
    return dspy.Prediction(score=score, feedback=feedback)
