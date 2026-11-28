"""Build Qwen3 ChatML prompts without importing transformers."""

from scripts.prelabel import posting_input, relevant_text

# Must match train/common.py SHORT_PROMPT verbatim.
SHORT_PROMPT = (
    "Extract the six job-eligibility knockout fields (degree, gpa_minimum, "
    "graduation_window, sponsorship, citizenship_or_clearance, term) from the "
    "posting as one JSON object with verbatim quotes."
)


def normalize_posting(posting: dict) -> dict[str, str]:
    """Return a posting dict with the keys posting_input and sanitize_labels read."""
    return {
        "title": "" if posting.get("title") is None else str(posting["title"]),
        "text": str(posting["text"]),
    }


def user_message(posting: dict) -> str:
    """Build the user message identically to scripts/make_sft.user_message."""
    norm = normalize_posting(posting)
    excerpt, _ = relevant_text(norm["text"])
    return posting_input(norm, excerpt)


def render_prompt(posting: dict, system: str = SHORT_PROMPT) -> str:
    """Render the Qwen3 ChatML prompt (add_generation_prompt=True, enable_thinking=False)."""
    user = user_message(posting)
    return (
        f"<|im_start|>system\n{system}<|im_end|>\n"
        f"<|im_start|>user\n{user}<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )
