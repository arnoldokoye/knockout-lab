"""AWS Lambda handler for quantized Qwen3-1.7B knockout field extraction."""

import base64
import binascii
import hmac
import json
import logging
import os
import time

from knockout.schema import empty_labels
from scripts.prelabel import sanitize_labels

# Works both when imported as deploy.handler (repo/tests) and as top-level handler (Lambda).
try:
    from deploy.prompt import normalize_posting, render_prompt
except ImportError:
    from prompt import normalize_posting, render_prompt

DEFAULT_MODEL_PATH = "/opt/model/model.gguf"
DEFAULT_MODEL_NAME = "knockout-q17-q4_k_m"
DEFAULT_MAX_CHARS = 30000
MAX_NEW_TOKENS = 1200

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "content-type, x-demo-key",
}

logger = logging.getLogger(__name__)
if not logger.handlers:
    logging.basicConfig(level=logging.INFO)

_MODEL = None


# Copied verbatim from train/predict.py.
def parse(raw):
    text = raw.strip()
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def load_model(model_path: str | None = None):
    """Load the GGUF model with llama-cpp-python (replaceable in tests)."""
    from llama_cpp import Llama

    path = model_path or os.environ.get("MODEL_PATH", DEFAULT_MODEL_PATH)
    return Llama(
        model_path=path,
        n_ctx=4096,
        n_threads=thread_count(),
        verbose=False,
    )


def thread_count() -> int:
    """N_THREADS overrides the CPU count (use the performance-core count on Apple Silicon hosts)."""
    raw = os.environ.get("N_THREADS", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return os.cpu_count() or 1


def get_model():
    """Lazily initialize and cache the model so Lambda init stays under 10s."""
    global _MODEL
    if _MODEL is None:
        _MODEL = load_model()
    return _MODEL


def _model_name() -> str:
    return os.environ.get("MODEL_NAME", DEFAULT_MODEL_NAME)


def _max_chars() -> int:
    return int(os.environ.get("MAX_CHARS", str(DEFAULT_MAX_CHARS)))


def _is_function_url_event(event: dict) -> bool:
    ctx = event.get("requestContext")
    return isinstance(ctx, dict) and isinstance(ctx.get("http"), dict)


def _http_response(status_code: int, payload: dict | None = None) -> dict:
    headers = dict(CORS_HEADERS)
    if payload is None:
        return {"statusCode": status_code, "headers": headers, "body": ""}
    headers["Content-Type"] = "application/json"
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(payload, ensure_ascii=False),
    }


def _check_demo_key(headers: dict) -> bool:
    expected = os.environ.get("DEMO_KEY")
    if not expected:
        return True
    lowered = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    provided = lowered.get("x-demo-key", "")
    return hmac.compare_digest(provided, expected)


def _parse_url_body(event: dict) -> tuple[dict | None, str | None]:
    raw_body = event.get("body")
    if raw_body is None or raw_body == "":
        return None, "request body is required"
    if event.get("isBase64Encoded"):
        try:
            raw_body = base64.b64decode(raw_body).decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            return None, "invalid base64 body"
    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, TypeError):
        return None, "body must be valid JSON"
    if not isinstance(payload, dict):
        return None, "body must be a JSON object"
    return payload, None


def _validate_payload(payload: object) -> tuple[dict[str, str] | None, int | None, str | None]:
    if not isinstance(payload, dict):
        return None, 400, "event must be a JSON object"
    title = payload.get("title")
    if title is not None and not isinstance(title, str):
        return None, 400, "title must be a string"
    text = payload.get("text")
    if not isinstance(text, str) or not text.strip():
        return None, 400, "text is required"
    if len(text) > _max_chars():
        return None, 413, f"text exceeds maximum length of {_max_chars()} characters"
    return normalize_posting({"title": title or "", "text": text}), None, None


def _predict(posting: dict[str, str]) -> dict:
    prompt = render_prompt(posting)
    started = time.monotonic()
    completion = get_model().create_completion(
        prompt,
        max_tokens=MAX_NEW_TOKENS,
        temperature=0.0,
        stop=["<|im_end|>"],
    )
    seconds = round(time.monotonic() - started, 3)
    raw = completion["choices"][0]["text"]

    parsed = parse(raw)
    valid = False
    if parsed is not None:
        try:
            labels = sanitize_labels(parsed, posting)
            valid = True
        except Exception:  # noqa: BLE001 - schema break falls back to empty_labels like score_preds.py
            labels = empty_labels()
    else:
        labels = empty_labels()

    logger.info("request chars=%d seconds=%.3f valid=%s", len(posting["text"]), seconds, valid)

    result = {
        "labels": labels,
        "valid": valid,
        "seconds": seconds,
        "model": _model_name(),
    }
    if os.environ.get("RETURN_RAW") == "1":
        result["raw"] = raw
    return result


def handler(event, context=None):
    """Handle direct Lambda invocations and Lambda Function URL HTTP events."""
    if isinstance(event, dict) and _is_function_url_event(event):
        method = str(event["requestContext"]["http"].get("method", "")).upper()
        if method == "OPTIONS":
            return _http_response(204)
        if method == "GET":
            return _http_response(200, {"status": "ok", "model": _model_name()})
        if method != "POST":
            return _http_response(405, {"error": f"method {method} not allowed"})
        if not _check_demo_key(event.get("headers") or {}):
            return _http_response(401, {"error": "unauthorized"})

        payload, err = _parse_url_body(event)
        if err is not None:
            return _http_response(400, {"error": err})
        posting, status, err = _validate_payload(payload)
        if err is not None:
            return _http_response(status, {"error": err})
        return _http_response(200, _predict(posting))

    posting, status, err = _validate_payload(event)
    if err is not None:
        return {"statusCode": status, "error": err}
    return _predict(posting)
