"""Persist candidate decisions and refuse to repeat an uncertain provider request."""

import hashlib
import json
import os
import threading
from uuid import uuid4

_reservation_lock = threading.Lock()
MAX_BYTES = 1_000_000


def _write(path, value):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    if len(data) > MAX_BYTES:
        raise ValueError("The candidate checkpoint exceeds its size limit.")
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    with temporary.open("xb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    temporary.replace(path)


def _read(path):
    with path.open("rb") as file:
        data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("The candidate checkpoint is too large.")
    return json.loads(data)


def run(folder, block, identity, action, *, request_limit, mode="normal"):
    """Run a block in an owned job directory. Action reserves only before a real request."""
    if mode not in {"normal", "forced"} or type(block) is not int or block < 0:
        raise ValueError("Invalid candidate checkpoint location.")
    if type(request_limit) is not int or not 1 <= request_limit <= 200:
        raise ValueError("Invalid candidate request limit.")
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, allow_nan=False).encode()).hexdigest()
    directory = folder / "candidate-checkpoints"
    directory.mkdir(exist_ok=True)
    name = f"{mode}-{block:04d}"
    completed, intent = directory / f"{name}.json", directory / f"{name}.intent"
    if completed.exists():
        cached = _read(completed)
        if cached.get("identity") != digest:
            raise ValueError("Candidate inputs changed. Start a new job to analyze this video again.")
        return cached["clips"], cached["info"]
    if intent.exists():
        raise RuntimeError("The previous AI request outcome is unknown. Start a new job to retry deliberately.")

    def reserve():
        with _reservation_lock:
            if completed.exists() or intent.exists():
                raise RuntimeError("This candidate request already has a saved outcome or a request in progress.")
            if sum(1 for _ in directory.glob("*.intent")) >= request_limit:
                raise RuntimeError("This job reached its candidate analysis request budget.")
            # Exclusive creation protects this block even if another worker discovers it.
            with intent.open("xb") as file:
                file.write(digest.encode("ascii"))
                file.flush()
                os.fsync(file.fileno())

    clips, info = action(reserve)
    _write(completed, {"identity": digest, "clips": clips, "info": info})
    return clips, info
