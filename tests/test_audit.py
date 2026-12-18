"""Independent checks against the live loopback gateway."""
import logging
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from time import perf_counter, sleep

import httpx
import pytest

from gateway import server
from gateway.client import Update
from gateway.reporting import check_denial, log


def test_received_replay(api, monkeypatch):
    created = api.create({"guest": "Audit", "nights": 1})
    assert created.status_code == 201
    booking = created.json()["id"]
    payload = {"nights": 4, "guest": "Ren\u00e9"}
    before = datetime.now(timezone.utc)
    change = Update.prepare(payload)
    after = datetime.now(timezone.utc)
    sleep(0.02)
    fresh = Update.prepare(payload)
    assert fresh.stamp != change.stamp and fresh.key != change.key

    received = []
    stack = server.app.middleware_stack

    async def observe(scope, receive, send):
        if scope["type"] != "http":
            return await stack(scope, receive, send)
        # Read before authentication because a denied request skips body parsing.
        chunks = []
        while True:
            event = await receive()
            assert event["type"] == "http.request"
            chunks.append(event["body"])
            if not event.get("more_body"):
                break
        raw = b"".join(chunks)
        headers = dict(scope["headers"])
        received.append((perf_counter(), scope["method"], scope["path"], raw,
                         headers[b"x-idempotency-key"], headers[b"x-idempotency-timestamp"],
                         b"authorization" in headers))
        pending = [{"type": "http.request", "body": raw}]

        async def forward():
            return pending.pop() if pending else await receive()

        await stack(scope, forward, send)

    monkeypatch.setattr(server.app, "middleware_stack", observe)
    first = api.put(booking, change)
    denied = api.put(booking, change, token=None)
    check_denial(denied)
    assert first.status_code == 200 and first.json()["id"] == booking
    assert server.bookings[booking] == payload
    one, two = received
    assert one[1:6] == two[1:6]
    assert one[6] and not two[6]
    assert one[1:3] == ("PUT", "/bookings/" + booking)
    raw, key, stamp = one[3:6]
    assert raw == '{"guest":"Ren\u00e9","nights":4}'.encode()
    assert sha256(raw + b"\n" + stamp).hexdigest().encode() == key
    dt = datetime.fromisoformat(stamp.decode())
    assert before <= dt <= after and dt.utcoffset() == timedelta(hours=5, minutes=30)
    gap = (two[0] - first.extensions["completed"]) * 1000
    log.info("server received replay booking=%s gap_ms=%.3f bytes=%d", booking, gap, len(raw))
    assert 0 <= gap <= 500


def test_cache_order_and_mutation(api, monkeypatch):
    booking = api.create({"guest": "Audit", "nights": 1}).json()["id"]
    original = Update.prepare({"guest": "Audit", "nights": 2})
    first = api.put(booking, original)
    assert first.status_code == 200
    lookups = []

    class ObservedCache(dict):
        def __contains__(self, key):
            lookups.append(key)
            return super().__contains__(key)

    monkeypatch.setattr(server, "cache", ObservedCache(server.cache))
    changed = replace(original, body=original.body.replace(b":2", b":9"))
    assert changed.body != original.body
    check_denial(api.put(booking, original, token=None))
    check_denial(api.put(booking, changed, token="invalid"))
    assert not lookups
    assert api.put(booking, changed).status_code == 409
    assert lookups == [(booking, original.key)]
    assert api.put(booking, original).content == first.content
    assert server.bookings[booking]["nights"] == 2
    broken = replace(original, body=b"{", key=sha256(b"{\n" + original.stamp.encode()).hexdigest())
    assert api.put(booking, broken).status_code == 422


def test_synthetic_alert(caplog):
    log.info("BEGIN SYNTHETIC detector check")
    try:
        with pytest.raises(AssertionError, match="HIGH RISK"):
            check_denial(httpx.Response(200, json={"guest": "Synthetic"}))
        assert any(r.name == "audit" and r.levelno == logging.CRITICAL
                   and "HIGH RISK" in r.message and "(200)" in r.message
                   for r in caplog.records)
    finally:
        log.info("END SYNTHETIC detector check")
