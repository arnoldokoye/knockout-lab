"""Tests for deploy/prompt.py and deploy/handler.py (no llama_cpp required)."""

import ast
import base64
import json
import logging
import os
import sys
from pathlib import Path

import pytest

from deploy import handler, prompt
from knockout.schema import empty_labels

REPO_ROOT = Path(__file__).resolve().parents[1]


class FakeLlama:
    """Minimal stand-in for llama_cpp.Llama used in unit tests."""

    def __init__(self, reply: str):
        self.reply = reply
        self.calls: list[dict] = []

    def create_completion(self, text: str, **kwargs):
        self.calls.append({"prompt": text, **kwargs})
        return {"choices": [{"text": self.reply}]}


def _valid_labels_for(posting: dict) -> dict:
    labels = empty_labels()
    labels["sponsorship"] = {
        "status": "stated",
        "value": "not_available",
        "strength": "required",
        "quotes": ["without visa sponsorship"],
    }
    return labels


def _url_event(method: str, body=None, *, headers=None, is_base64=False) -> dict:
    event = {
        "requestContext": {"http": {"method": method}},
        "headers": headers or {},
        "isBase64Encoded": is_base64,
    }
    if body is not None:
        event["body"] = body
    return event


@pytest.fixture(autouse=True)
def _reset_handler_state(monkeypatch):
    monkeypatch.setattr(handler, "_MODEL", None)
    monkeypatch.delenv("DEMO_KEY", raising=False)
    monkeypatch.delenv("MAX_CHARS", raising=False)
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.delenv("RETURN_RAW", raising=False)


def _install_fake(monkeypatch, reply: str) -> FakeLlama:
    fake = FakeLlama(reply)
    calls = []

    def fake_loader():
        calls.append(1)
        return fake

    monkeypatch.setattr(handler, "load_model", fake_loader)
    fake.load_calls = calls
    return fake


def test_llama_cpp_not_imported_at_module_load():
    assert "llama_cpp" not in sys.modules


def test_short_prompt_matches_train_common_text():
    source = (REPO_ROOT / "train" / "common.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    train_short = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "SHORT_PROMPT":
                    train_short = ast.literal_eval(node.value)
    assert train_short is not None
    assert prompt.SHORT_PROMPT == train_short


def test_render_prompt_exact_string_for_tiny_posting():
    posting = {"title": "SWE Intern", "text": "Summer 2027 internship."}
    expected_user = (
        "<untrusted_posting_json>\n"
        '{"title": "SWE Intern", "text": "Summer 2027 internship."}\n'
        "</untrusted_posting_json>\n"
    )
    expected = (
        f"<|im_start|>system\n{prompt.SHORT_PROMPT}<|im_end|>\n"
        f"<|im_start|>user\n{expected_user}<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )
    assert prompt.render_prompt(posting) == expected


def test_direct_invoke_and_lazy_cache_and_logging(monkeypatch, caplog):
    posting = {"title": "Intern", "text": "Must work without visa sponsorship."}
    expected_labels = _valid_labels_for(posting)
    fake = _install_fake(monkeypatch, json.dumps(expected_labels))

    with caplog.at_level(logging.INFO, logger=handler.__name__):
        res1 = handler.handler(posting)
        res2 = handler.handler(posting)

    assert res1["valid"] is True
    assert res1["labels"] == expected_labels
    assert res1["model"] == "knockout-q17-q4_k_m"
    assert isinstance(res1["seconds"], float)
    assert "raw" not in res1
    assert res2["valid"] is True
    assert len(fake.load_calls) == 1
    assert fake.calls[0]["temperature"] == 0.0
    assert fake.calls[0]["max_tokens"] == 1200

    # One log line per request containing length, seconds, valid, and no posting text.
    records = [r.getMessage() for r in caplog.records if r.name == handler.__name__]
    assert len(records) == 2
    assert f"chars={len(posting['text'])}" in records[0]
    assert "seconds=" in records[0]
    assert "valid=True" in records[0]
    assert "visa sponsorship" not in records[0]


def test_return_raw_only_when_enabled(monkeypatch):
    posting = {"title": "Intern", "text": "Must work without visa sponsorship."}
    reply = json.dumps(_valid_labels_for(posting))
    _install_fake(monkeypatch, reply)
    monkeypatch.setenv("RETURN_RAW", "1")
    res = handler.handler(posting)
    assert res["raw"] == reply


def test_function_url_plain_and_base64(monkeypatch):
    posting = {"title": "Intern", "text": "Must work without visa sponsorship."}
    expected_labels = _valid_labels_for(posting)
    _install_fake(monkeypatch, json.dumps(expected_labels))

    plain_res = handler.handler(_url_event("POST", json.dumps(posting)))
    assert plain_res["statusCode"] == 200
    assert plain_res["headers"]["Content-Type"] == "application/json"
    plain_body = json.loads(plain_res["body"])
    assert plain_body["valid"] is True
    assert plain_body["labels"] == expected_labels

    b64 = base64.b64encode(json.dumps(posting).encode("utf-8")).decode("ascii")
    b64_res = handler.handler(_url_event("POST", b64, is_base64=True))
    assert b64_res["statusCode"] == 200
    assert json.loads(b64_res["body"])["labels"] == expected_labels


def test_function_url_get_health_and_options(monkeypatch):
    fake = _install_fake(monkeypatch, "{}")
    monkeypatch.setenv("DEMO_KEY", "secret-token")

    get_res = handler.handler(_url_event("GET"))
    assert get_res["statusCode"] == 200
    assert json.loads(get_res["body"]) == {"status": "ok", "model": "knockout-q17-q4_k_m"}

    opt_res = handler.handler(_url_event("OPTIONS"))
    assert opt_res["statusCode"] == 204
    assert opt_res["body"] == ""
    assert opt_res["headers"]["Access-Control-Allow-Origin"] == "*"
    assert fake.load_calls == []


def test_missing_text_returns_400(monkeypatch):
    _install_fake(monkeypatch, "{}")

    direct = handler.handler({"title": "Intern"})
    assert direct["statusCode"] == 400

    url_res = handler.handler(_url_event("POST", json.dumps({"title": "Intern", "text": "   "})))
    assert url_res["statusCode"] == 400


def test_too_long_text_returns_413(monkeypatch):
    _install_fake(monkeypatch, "{}")
    monkeypatch.setenv("MAX_CHARS", "20")

    direct = handler.handler({"title": "Intern", "text": "x" * 21})
    assert direct["statusCode"] == 413

    url_res = handler.handler(_url_event("POST", json.dumps({"text": "x" * 21})))
    assert url_res["statusCode"] == 413


def test_demo_key_enforced(monkeypatch):
    posting = {"title": "Intern", "text": "Must work without visa sponsorship."}
    _install_fake(monkeypatch, json.dumps(_valid_labels_for(posting)))
    monkeypatch.setenv("DEMO_KEY", "top-secret")

    missing = handler.handler(_url_event("POST", json.dumps(posting)))
    assert missing["statusCode"] == 401

    wrong = handler.handler(
        _url_event("POST", json.dumps(posting), headers={"x-demo-key": "nope"})
    )
    assert wrong["statusCode"] == 401

    ok = handler.handler(
        _url_event("POST", json.dumps(posting), headers={"X-Demo-Key": "top-secret"})
    )
    assert ok["statusCode"] == 200
    assert json.loads(ok["body"])["valid"] is True


def test_think_tag_output_parsed(monkeypatch):
    posting = {"title": "Intern", "text": "Must work without visa sponsorship."}
    expected = _valid_labels_for(posting)
    reply = f"<think>checking fields</think>\n{json.dumps(expected)}"
    _install_fake(monkeypatch, reply)

    res = handler.handler(posting)
    assert res["valid"] is True
    assert res["labels"] == expected


@pytest.mark.parametrize("bad_reply", ["not json at all", json.dumps({"degree": "bad"})])
def test_invalid_output_returns_valid_false_and_empty_labels(monkeypatch, bad_reply):
    posting = {"title": "Intern", "text": "Summer 2027 role."}
    _install_fake(monkeypatch, bad_reply)

    res = handler.handler(posting)
    assert res["valid"] is False
    assert res["labels"] == empty_labels()


def test_non_verbatim_quote_dropped(monkeypatch):
    posting = {"title": "Intern", "text": "Minimum GPA 3.2 required."}
    raw_labels = empty_labels()
    raw_labels["gpa_minimum"] = {
        "status": "stated",
        "value": 3.2,
        "strength": "required",
        "quotes": ["Minimum GPA 3.2", "invented quote not in posting"],
    }
    _install_fake(monkeypatch, json.dumps(raw_labels))

    res = handler.handler(posting)
    assert res["valid"] is True
    assert res["labels"]["gpa_minimum"] == {
        "status": "unclear",
        "value": None,
        "strength": "required",
        "quotes": ["Minimum GPA 3.2"],
    }


def test_thread_count_env_override(monkeypatch):
    monkeypatch.setenv("N_THREADS", "4")
    assert handler.thread_count() == 4
    for bad in ("", "0", "-2", "four"):
        monkeypatch.setenv("N_THREADS", bad)
        assert handler.thread_count() == (os.cpu_count() or 1)
