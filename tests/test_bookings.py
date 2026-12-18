from dataclasses import replace
from hashlib import sha256
from uuid import UUID, uuid4

import httpx
import pytest

from gateway.client import Update
from gateway.reporting import check_denial, log

INITIAL = {"guest": "Ada", "nights": 1}
UPDATED = {"nights": 3, "guest": "Zo\u00eb"}


@pytest.fixture
def booking(api):
    response = api.create(INITIAL)
    assert response.status_code == 201
    return response.json()["id"]


@pytest.fixture
def change():
    return Update.prepare(UPDATED)


def test_create(api):
    response = api.create(INITIAL)
    assert response.status_code == 201
    booking_id = response.json()["id"]
    assert UUID(booking_id).version == 4
    assert response.json() == {"id": booking_id, **INITIAL}


def test_authenticated_update(api, booking, change):
    assert change.body == '{"guest":"Zo\u00eb","nights":3}'.encode()
    assert change.stamp.endswith("+05:30")
    assert change.key == sha256(change.body + b"\n" + change.stamp.encode()).hexdigest()
    response = api.put(booking, change)
    assert response.status_code == 200
    assert response.headers["X-Replayed"] == "false"
    assert response.json() == {"id": booking, "update_id": response.json()["update_id"], **UPDATED}


def test_authenticated_retry(api, booking, change):
    first = api.put(booking, change)
    retry = api.put(booking, change)
    assert first.status_code == retry.status_code == 200
    assert first.content == retry.content
    assert retry.headers["X-Replayed"] == "true"


def test_unauthenticated_replay(api, booking, change):
    first = api.put(booking, change)
    replay = api.put(booking, change, token=None)
    gap = 1000 * (replay.request.extensions["started"] - first.extensions["completed"])
    log.info("unauthenticated replay gap_ms=%.3f", gap)
    check_denial(replay)
    assert first.status_code == 200
    assert "Authorization" not in replay.request.headers
    assert first.request.content == replay.request.content == change.body
    assert replay.request.headers["X-Idempotency-Key"] == change.key
    assert replay.headers["WWW-Authenticate"] == "Bearer"
    assert 0 <= gap <= 500


def test_conflict(api, booking, change):
    first = api.put(booking, change)
    altered = replace(change, body=change.body + b" ")
    assert api.put(booking, altered).status_code == 409
    check_denial(api.put(booking, altered, token="wrong"))
    assert api.put(booking, change).content == first.content


@pytest.mark.parametrize("key", ["invalid", "0" * 64])
def test_invalid_key(api, booking, change, key):
    invalid = replace(change, key=key)
    assert api.put(booking, invalid).status_code == 400
    check_denial(api.put(booking, invalid, token=None))


def test_unknown(api, change):
    assert api.put(uuid4().hex, change).status_code == 404


def test_malformed(api, booking):
    assert api.create({"nights": 0}).status_code == 422
    assert api.put(booking, Update.prepare({"guest": "", "nights": "3"})).status_code == 422
    response = api.http.post("/bookings", content=b"{", headers={"Content-Type": "application/json"})
    assert response.status_code == 422


@pytest.mark.parametrize("status,body", [(200, {}), (401, UPDATED)])
def test_detector(status, body, monkeypatch):
    messages = []
    monkeypatch.setattr(log, "critical", messages.append)
    with pytest.raises(AssertionError, match="HIGH RISK"):
        check_denial(httpx.Response(status, json=body))
    assert messages
