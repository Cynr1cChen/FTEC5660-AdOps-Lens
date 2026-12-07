"""Atomic on-disk snapshots and ordered events for local investigation runs."""

import json
import os
import re
import tempfile
import threading
from copy import deepcopy
from pathlib import Path

RUN_ID = re.compile(r"run_[a-f0-9]{20,32}")
TERMINAL = {"AWAITING_SUPPLEMENT", "COMPLETED", "FAILED"}


class RunStore:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.creation_lock = threading.Lock()
        self._locks = {}

    def lock(self, run_id):
        # A single worker process is used by the local demo server.
        with self.creation_lock:
            return self._locks.setdefault(run_id, threading.Lock())

    def path(self, run_id):
        if not RUN_ID.fullmatch(run_id):
            raise FileNotFoundError(run_id)
        return self.directory / (run_id + ".json")

    def get(self, run_id):
        return json.loads(self.path(run_id).read_text(encoding="utf-8"))

    def save(self, run):
        target = self.path(run["run_id"])
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory, delete=False) as file:
            temporary = Path(file.name)
            try:
                json.dump(run, file, ensure_ascii=False, allow_nan=False)
                file.close()
                os.replace(temporary, target)
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise

    def event(self, run, event_type, payload):
        run["last_seq"] += 1
        run["_events"].append({
            "seq": run["last_seq"], "run_id": run["run_id"], "snapshot_version": run["snapshot_version"],
            "event_type": event_type, "payload": deepcopy(payload),
        })
        self.save(run)

    def recorded(self, predicate):
        for path in sorted(self.directory.glob("run_*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            run = self.get(path.stem)
            if (run["status"] in TERMINAL - {"FAILED"} and run["mode"] == "agent"
                and run.get("model_call_status") in {"SUCCEEDED", "NOT_REQUIRED"} and predicate(run)):
                return run
        return None

    @staticmethod
    def public(run):
        return {key: value for key, value in run.items() if not key.startswith("_")}
