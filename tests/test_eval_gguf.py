"""Tests for scripts/eval_gguf.py using an in-process fake llama-server."""

import contextlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from knockout.schema import empty_labels
from scripts import eval_gguf


@contextlib.contextmanager
def fake_llama_server(responses_by_prompt: dict[str, str]):
    """Run a minimal fake llama-server on an ephemeral loopback port and record requests."""
    recorded: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            recorded.append({"path": self.path, "body": body})
            content = responses_by_prompt[body["prompt"]]
            payload = json.dumps({"content": content}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):  # noqa: A002 - silence server stderr in pytest
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}", recorded
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")


def test_eval_gguf_requests_parsing_and_output(tmp_path):
    labels_plain = empty_labels()
    labels_think = empty_labels()
    labels_think["sponsorship"] = {
        "status": "stated",
        "value": "not_available",
        "strength": "required",
        "quotes": ["No sponsorship."],
    }

    prompts = [
        {"id": "p1", "prompt": "<|im_start|>user\nPosting 1<|im_end|>\n<|im_start|>assistant\n"},
        {"id": "p2", "prompt": "<|im_start|>user\nPosting 2<|im_end|>\n<|im_start|>assistant\n"},
        {"id": "p3", "prompt": "<|im_start|>user\nPosting 3<|im_end|>\n<|im_start|>assistant\n"},
    ]
    canned = {
        prompts[0]["prompt"]: json.dumps(labels_plain),
        prompts[1]["prompt"]: (
            "<think>checking {ignored: 1} before answer</think>\n" + json.dumps(labels_think)
        ),
        prompts[2]["prompt"]: "not valid json at all",
    }

    prompts_path = tmp_path / "prompts_test80.jsonl"
    out_path = tmp_path / "preds.jsonl"
    _write_jsonl(prompts_path, prompts)

    with fake_llama_server(canned) as (url, recorded):
        eval_gguf.main(["--prompts", str(prompts_path), "--out", str(out_path), "--url", url])

    # Check request paths and fields.
    assert len(recorded) == 3
    for req, expected_prompt in zip(recorded, prompts, strict=True):
        assert req["path"] == "/completion"
        assert req["body"] == {
            "prompt": expected_prompt["prompt"],
            "temperature": 0,
            "n_predict": 1200,
            "cache_prompt": False,
        }

    # Check output format, ordering, and parsed results.
    out_rows = eval_gguf.read_jsonl(out_path)
    assert [row["id"] for row in out_rows] == ["p1", "p2", "p3"]
    for row in out_rows:
        assert set(row.keys()) == {"id", "raw", "labels", "seconds"}
        assert isinstance(row["seconds"], (int, float))
        assert row["seconds"] >= 0

    assert out_rows[0]["labels"] == labels_plain
    assert out_rows[0]["raw"] == canned[prompts[0]["prompt"]]

    assert out_rows[1]["labels"] == labels_think
    assert out_rows[1]["raw"].startswith("<think>")

    assert out_rows[2]["labels"] is None
    assert out_rows[2]["raw"] == "not valid json at all"


def test_eval_gguf_resume_skips_existing_and_preserves_order(tmp_path):
    labels_a = empty_labels()
    labels_cached = empty_labels()
    labels_cached["gpa_minimum"] = {
        "status": "stated",
        "value": 3.5,
        "strength": "required",
        "quotes": ["GPA 3.5+"],
    }

    prompts = [
        {"id": "p1", "prompt": "PROMPT_1"},
        {"id": "p2", "prompt": "PROMPT_2"},
        {"id": "p3", "prompt": "PROMPT_3"},
    ]
    canned = {
        "PROMPT_1": json.dumps(labels_a),
        "PROMPT_2": "SHOULD_NOT_BE_CALLED",
        "PROMPT_3": "{broken",
    }

    prompts_path = tmp_path / "prompts.jsonl"
    out_path = tmp_path / "preds.jsonl"
    _write_jsonl(prompts_path, prompts)
    cached_row = {"id": "p2", "raw": "cached_raw", "labels": labels_cached, "seconds": 1.234}
    _write_jsonl(out_path, [cached_row])

    with fake_llama_server(canned) as (url, recorded):
        eval_gguf.evaluate(prompts_path, out_path, url=url)

    # Server was only called for the two missing IDs.
    assert [req["body"]["prompt"] for req in recorded] == ["PROMPT_1", "PROMPT_3"]

    # Output contains all 3 rows in original input order, preserving the cached row.
    out_rows = eval_gguf.read_jsonl(out_path)
    assert [row["id"] for row in out_rows] == ["p1", "p2", "p3"]
    assert out_rows[0]["labels"] == labels_a
    assert out_rows[1] == cached_row
    assert out_rows[2]["labels"] is None


def test_parse_edge_cases():
    assert eval_gguf.parse("") is None
    assert eval_gguf.parse("[1, 2, 3]") is None
    assert eval_gguf.parse("prefix {\"a\": 1} suffix") == {"a": 1}
    assert eval_gguf.parse("<think>{\"wrong\": true}</think> {\"right\": 2}") == {"right": 2}
