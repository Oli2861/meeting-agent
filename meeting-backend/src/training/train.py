import logging
import os

import dspy

from adapters.DspyMeetingAgent import (
    DspyMeetingAgent,
    ollama_api_base,
    optimized_prompt_path,
)
from training.meeting_dataset import split
from training.metric import metric

# Budget in full passes over train + val: the last run found its best prompt after about 4 passes
# (250 of 456 calls) and did not improve after that.
MAX_FULL_EVALS = 5

is_local_model = True
if is_local_model:
    model_name = "ollama_chat/qwen3:30b-a3b-instruct-2507-q4_K_M"
    reflection_lm = dspy.LM(
        model_name,
        api_base=ollama_api_base(),
        temperature=1.0,
        max_tokens=16000,
    )
    logging.info("Using local model %s", model_name)
else:
    model_name = "openai/gpt-5-nano"
    reflection_lm = dspy.LM(
        model_name,
        api_key=os.environ["OPENAI_API_KEY"],
        reasoning_effort="minimal",
        temperature=1.0,
        max_tokens=16000,
    )
    logging.info("Using hosted model %s", model_name)


def train_DspyMeetingAgent():
    train, val, test = split()
    agent = DspyMeetingAgent(
        "ollama_chat/qwen3:30b-a3b-instruct-2507-q4_K_M"
        if is_local_model
        else "openai/gpt-5-nano"
    )
    evaluate = dspy.Evaluate(
        devset=test, metric=metric, num_threads=1, display_progress=True
    )
    optimizer = dspy.GEPA(
        metric=metric,
        reflection_lm=reflection_lm,
        max_full_evals=MAX_FULL_EVALS,
        num_threads=1,
    )

    with dspy.context(lm=agent.lm):
        before = evaluate(agent.response_agent).score

        optimized: dspy.Module = optimizer.compile(
            agent.response_agent.deepcopy(), trainset=train, valset=val
        )

        after = evaluate(optimized).score

    logging.info("Test score: %.1f before, %.1f after GEPA", before, after)

    if after <= before:
        logging.warning("Not saving: the optimized prompt is not better")
        return
    else:
        path = optimized_prompt_path(agent.model)
        optimized.save(path)
        logging.info("Saved the optimized prompt to %s", path)


if __name__ == "__main__":
    logging.getLogger(__name__)
    logging.basicConfig(level=logging.INFO)
    train_DspyMeetingAgent()
