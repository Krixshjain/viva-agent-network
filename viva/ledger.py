"""The record of everything that happened. Entries are only ever added.

Each entry stores the hash of the one before it, so editing or removing an old entry breaks the chain.
Reputation is worked out from this record and is never stored as a number someone could change.
"""

import hashlib
import json
import time


class Ledger:
    def __init__(self, path: str | None = None):
        self.entries: list[dict] = []
        self._path = path
        if path:
            open(path, "w").close()

    def add(self, kind: str, who: str, text: str, why: str = "", **data) -> dict:
        entry = {
            "n": len(self.entries) + 1,
            "time": time.time(),
            "kind": kind,
            "who": who,
            "text": text,
            "why": why,
            "data": data,
            "previous": self.entries[-1]["hash"] if self.entries else "",
        }
        entry["hash"] = self._hash(entry)
        self.entries.append(entry)
        if self._path:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def intact(self) -> bool:
        previous = ""
        for entry in self.entries:
            if entry["previous"] != previous or entry["hash"] != self._hash(entry):
                return False
            previous = entry["hash"]
        return True

    @staticmethod
    def _hash(entry: dict) -> str:
        body = {k: v for k, v in entry.items() if k != "hash"}
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
