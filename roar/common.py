"""Shared helpers for the ROAR training and prediction scripts (no repo imports, so the
roar/ folder plus data/sft/ is all that has to be copied to the cluster)."""

import json

SHORT_PROMPT = ("Extract the six job-eligibility knockout fields (degree, gpa_minimum, "
                "graduation_window, sponsorship, citizenship_or_clearance, term) from the "
                "posting as one JSON object with verbatim quotes.")


def read_jsonl(path):
    with open(path, encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def chat_text(tokenizer, messages, add_generation_prompt):
    kwargs = dict(tokenize=False, add_generation_prompt=add_generation_prompt)
    try:  # Qwen3 templates take enable_thinking; others ignore or reject it.
        return tokenizer.apply_chat_template(messages, enable_thinking=False, **kwargs)
    except TypeError:
        return tokenizer.apply_chat_template(messages, **kwargs)
