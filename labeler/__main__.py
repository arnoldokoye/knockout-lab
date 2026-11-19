"""Serve the labeling page and persist labels on loopback."""

import argparse
import json
import random
import statistics
import threading
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from knockout.schema import validate_labels


PAGE = Path(__file__).with_name("index.html")
DEFAULT_DATA = Path(__file__).resolve().parents[1] / "data"


def read_jsonl(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def mixed_order(pool):
    """Spread each group through the queue with a random position in each interval."""
    groups = {}
    for row in pool:
        groups.setdefault((row["split"], row["blind"]), []).append(row["id"])

    rng = random.SystemRandom()
    ranked = []
    for group in groups.values():
        rng.shuffle(group)
        ranked.extend(
            ((index + rng.random()) / len(group), posting_id)
            for index, posting_id in enumerate(group)
        )
    return [posting_id for _, posting_id in sorted(ranked, key=lambda item: item[0])]


class LabelStore:
    def __init__(self, directory):
        pool = read_jsonl(directory / "gold_pool.jsonl")
        self.pool = {row["id"]: row for row in pool}
        self.order = mixed_order(pool)
        self.path = directory / "labels.jsonl"
        self.latest = {
            row["id"]: row for row in read_jsonl(self.path) if row["id"] in self.pool
        }
        self.prelabels = {}
        for row in read_jsonl(directory / "prelabels.jsonl"):
            posting = self.pool.get(row["id"])
            if posting is None or posting["blind"]:
                continue
            try:
                validate_labels(row["labels"], posting["text"], title=posting["title"])
            except (KeyError, ValueError):
                continue
            self.prelabels[row["id"]] = {
                "backend": row["backend"],
                "labels": row["labels"],
            }
        self.lock = threading.Lock()

    def progress(self):
        times = [row["seconds_spent"] for row in self.latest.values()]
        return {
            "done": len(self.latest),
            "total": len(self.pool),
            "blind_done": sum(self.pool[posting_id]["blind"] for posting_id in self.latest),
            "median_seconds": statistics.median(times) if times else None,
        }

    def next_posting(self, skipped):
        with self.lock:
            for posting_id in self.order:
                if posting_id in self.latest or posting_id in skipped:
                    continue
                posting = self.pool[posting_id]
                return {
                    "posting": posting,
                    "prelabel": self.prelabels.get(posting_id),
                    "progress": self.progress(),
                }
            return {"posting": None, "prelabel": None, "progress": self.progress()}

    def save(self, request):
        if not isinstance(request, dict):
            raise ValueError("Expected a label record.")
        posting_id = request.get("id")
        if type(posting_id) not in (str, int) or posting_id not in self.pool:
            raise ValueError("Unknown posting.")
        posting = self.pool[posting_id]
        labels = request.get("labels")
        notes = request.get("notes")
        unusable = request.get("unusable")
        seconds = request.get("seconds_spent")
        if not isinstance(notes, str) or type(unusable) is not bool:
            raise ValueError("Expected notes and an unusable flag.")
        if type(seconds) not in (int, float) or not 0 <= seconds <= 86400 * 365:
            raise ValueError("Expected nonnegative seconds spent.")
        validate_labels(labels, posting["text"], title=posting["title"])
        prelabel = self.prelabels.get(posting_id)
        record = {
            "id": posting_id,
            "labels": labels,
            "notes": notes,
            "unusable": unusable,
            "mode": "blind" if posting["blind"] else "prefilled",
            "prelabel_backend": prelabel["backend"] if prelabel else None,
            "seconds_spent": seconds,
            "saved_at": datetime.now(timezone.utc).isoformat(),
        }
        with self.lock:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            self.latest[posting_id] = record
            return self.progress()


class LabelHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Access logs can contain local posting IDs in URLs.
        pass

    def reply(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, status, payload):
        self.reply(status, json.dumps(payload).encode(), "application/json; charset=utf-8")

    def local_request(self):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in hosts and (
            origin is None or origin in {f"http://{host}" for host in hosts}
        ):
            return True
        self.reply_json(HTTPStatus.FORBIDDEN, {"error": "Use the local labeling URL."})
        return False

    def do_GET(self):
        if not self.local_request():
            return
        url = urlsplit(self.path)
        if url.path == "/":
            self.reply(HTTPStatus.OK, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/api/next":
            try:
                skip_ids = json.loads(parse_qs(url.query).get("skip", ["[]"])[0])
                if not isinstance(skip_ids, list) or any(
                    type(item) not in (str, int) for item in skip_ids
                ):
                    raise ValueError
            except ValueError:
                self.reply_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid skip list."})
                return
            response = self.server.store.next_posting(set(skip_ids))
            self.reply_json(HTTPStatus.OK, response)
        else:
            self.reply_json(HTTPStatus.NOT_FOUND, {"error": "Unknown path."})

    def do_POST(self):
        if not self.local_request():
            return
        if self.path != "/api/save":
            self.reply_json(HTTPStatus.NOT_FOUND, {"error": "Unknown path."})
            return
        if self.headers.get_content_type() != "application/json":
            self.reply_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected JSON."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1_000_000:
                raise ValueError("Invalid request size.")
            request = json.loads(self.rfile.read(size))
            progress = self.server.store.save(request)
        except (ValueError, OverflowError) as error:
            self.reply_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        self.reply_json(HTTPStatus.OK, {"progress": progress})


def make_server(directory, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), LabelHandler, bind_and_activate=False)
    try:
        server.store = LabelStore(directory)
        server.server_bind()
        server.server_activate()
    except Exception:
        server.server_close()
        raise
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    args = parser.parse_args()
    with make_server(args.data_dir, args.port) as server:
        print(f"Labeling page at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
