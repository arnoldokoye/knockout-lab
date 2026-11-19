import io
import json
from http.client import HTTPResponse
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from knockout.schema import empty_labels
from labeler.__main__ import LabelHandler, LabelStore


class MemorySocket:
    def __init__(self, request=b""):
        self.request = request
        self.response = bytearray()

    def makefile(self, mode, *args):
        assert mode == "rb"
        return io.BytesIO(self.request)

    def sendall(self, data):
        self.response.extend(data)


def request(store, method, path, body=None):
    encoded_body = b"" if body is None else json.dumps(body).encode()
    headers = (
        f"{method} {path} HTTP/1.0\r\n"
        "Host: 127.0.0.1:8765\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(encoded_body)}\r\n\r\n"
    )
    socket = MemorySocket(headers.encode() + encoded_body)
    server = SimpleNamespace(server_port=8765, store=store)
    LabelHandler(socket, ("127.0.0.1", 49152), server)
    response = HTTPResponse(MemorySocket(bytes(socket.response)))
    response.begin()
    return response.status, json.loads(response.read())


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def store(tmp_path):
    pool = [
        {"id": 1, "title": "Engineering Intern", "text": "Minimum\nGPA of 3.0.",
         "split": "dev", "blind": False},
        {"id": 2, "title": "PhD Intern", "text": "Apply with a portfolio.",
         "split": "test", "blind": True},
    ]
    write_jsonl(tmp_path / "gold_pool.jsonl", pool)
    write_jsonl(
        tmp_path / "prelabels.jsonl",
        [{"id": row["id"], "backend": "fake", "labels": empty_labels()} for row in pool],
    )
    return LabelStore(tmp_path)


def save_payload(posting_id, labels=None, **overrides):
    return {
        "id": posting_id,
        "labels": empty_labels() if labels is None else labels,
        "notes": "",
        "unusable": False,
        "seconds_spent": 45,
        **overrides,
    }


def test_server_rejects_non_substring_quotes(store):
    labels = empty_labels()
    labels["gpa_minimum"] = {
        "status": "stated", "value": 3.0, "strength": "required",
        "quotes": ["GPA of 3.5"],
    }
    status, response = request(store, "POST", "/api/save", save_payload(1, labels))
    assert status == 400
    assert "verbatim substring" in response["error"]
    assert not store.path.exists()

    labels["gpa_minimum"]["quotes"] = ["Minimum GPA of 3.0."]
    assert request(store, "POST", "/api/save", save_payload(1, labels))[0] == 200


def test_saves_append_and_progress_uses_last_write(store):
    first = save_payload(1, notes="Initial label.")
    second = save_payload(1, notes="Corrected label.", seconds_spent=19)
    assert request(store, "POST", "/api/save", first)[0] == 200
    original = store.path.read_text(encoding="utf-8")
    assert request(store, "POST", "/api/save", second)[0] == 200
    current = store.path.read_text(encoding="utf-8")
    assert current.startswith(original)
    rows = [json.loads(line) for line in current.splitlines()]
    assert [row["notes"] for row in rows] == ["Initial label.", "Corrected label."]
    assert rows[0]["mode"] == "prefilled"
    assert rows[0]["prelabel_backend"] == "fake"
    assert rows[0]["saved_at"]

    restarted = LabelStore(store.path.parent)
    status, response = request(restarted, "GET", "/api/next")
    assert status == 200
    assert restarted.latest[1]["notes"] == "Corrected label."
    assert response["posting"]["id"] == 2
    assert response["progress"] == {
        "done": 1, "total": 2, "blind_done": 0, "median_seconds": 19,
    }


def test_blind_posting_never_returns_prelabels(store):
    status, response = request(store, "GET", f"/api/next?skip={quote('[1]')}")
    assert status == 200
    assert response["posting"]["id"] == 2
    assert response["posting"]["blind"] is True
    assert response["prelabel"] is None

    status, response = request(store, "GET", f"/api/next?skip={quote('[2]')}")
    assert status == 200
    assert response["posting"]["id"] == 1
    assert response["prelabel"] == {"backend": "fake", "labels": empty_labels()}

    labels = empty_labels()
    labels["degree"] = {
        "status": "stated",
        "value": {"min_level": "phd", "kind": "enrolled_in", "fields": []},
        "strength": "required",
        "quotes": ["PhD Intern"],
    }
    status, response = request(
        store, "POST", "/api/save",
        save_payload(2, labels, mode="prefilled", prelabel_backend="fake"),
    )
    assert status == 200
    assert response["progress"]["blind_done"] == 1
    row = json.loads(store.path.read_text(encoding="utf-8"))
    assert row["mode"] == "blind"
    assert row["prelabel_backend"] is None


def test_blind_queue_serves_only_blind_postings_without_prelabels(tmp_path):
    import json
    from labeler.__main__ import LabelStore
    rows = [
        {"id": "a", "title": "Intern", "text": "Body a", "split": "test", "blind": True},
        {"id": "b", "title": "Intern", "text": "Body b", "split": "dev", "blind": False},
    ]
    (tmp_path / "gold_pool.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    store = LabelStore(tmp_path, queue="blind")
    first = store.next_posting(set())
    assert first["posting"]["id"] == "a" and first["prelabel"] is None
    assert store.next_posting({"a"})["posting"] is None
    assert store.progress()["total"] == 1
