import json
from dataclasses import dataclass

from .security import TOKEN, digest, timestamp


@dataclass(frozen=True)
class Update:
    body: bytes
    stamp: str
    key: str

    @classmethod
    def prepare(cls, payload):
        body = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
        stamp = timestamp()
        return cls(body, stamp, digest(body, stamp))


class Client:
    def __init__(self, http):
        self.http = http

    def create(self, payload):
        return self.http.post("/bookings", json=payload)

    def put(self, booking_id, update, token=TOKEN):
        headers = {"Content-Type": "application/json",
                   "X-Idempotency-Key": update.key,
                   "X-Idempotency-Timestamp": update.stamp}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        return self.http.put(f"/bookings/{booking_id}", headers=headers, content=update.body)
