# Frugal Testing Q2 | Booking replay assessment

Python 3.12, FastAPI, Uvicorn, HTTPX and pytest. All calls target a local gateway. No external booking service is involved.

## Run in PowerShell from the project root

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
if (!(Test-Path .env)) {
    .\.venv\Scripts\python -c "import secrets,pathlib; pathlib.Path('.env').write_text('BOOKING_TOKEN='+secrets.token_hex(32))"
}
.\.venv\Scripts\python -m pytest -q --tb=short
```

For subsequent runs use only the pytest command. The fixture starts a real single-worker HTTP server on 127.0.0.1, waits for startup and shuts it down after testing. Allow loopback traffic. BOOKING_PORT defaults to 0 for an available port. Environment variables take precedence over .env. BOOKING_TOKEN must contain 32-128 URL-safe letters, digits, underscores or hyphens. Keep it private.

To run a separate manual server, use the following command and stop with Ctrl+C. Tests always start their own instance.

```powershell
.\.venv\Scripts\python -m uvicorn gateway.server:app --host 127.0.0.1 --port 8000
```

## Layout

```text
.
|-- .env.example, .gitignore, requirements.txt, pytest.ini, README.md
|-- gateway/
|   |-- __init__.py
|   |-- server.py       routes and in-memory state
|   |-- models.py       booking validation
|   |-- security.py     token, clock and key rules
|   |-- client.py       HTTPX calls and immutable replay data
|   +-- reporting.py    audit hooks and denial check
|-- tests/
|   |-- conftest.py     server lifecycle
|   +-- test_bookings.py
+-- reports/
    |-- results.xml     JUnit, replaced each run
    +-- audit.log       request evidence, replaced each run
```

## Protocol and replay sequence

1. Public POST /bookings accepts application/json such as `{"guest":"Ada","nights":1}`. Both routes require a trimmed nonempty guest name up to 100 characters and an integer nights from 1 to 365. Extra fields are rejected. Read the generated UUID from the 201 JSON field id.
2. Serialize the full replacement object once with Python json.dumps, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False. Encode UTF-8 without BOM or trailing newline. Generate X-Idempotency-Timestamp in Indian Standard Time (fixed UTC+05:30) using ISO 8601 with six fractional digits.
3. X-Idempotency-Key is the lowercase hex SHA-256 of the exact body bytes followed by one LF byte and the UTF-8 timestamp header. Retain all three in memory for this operation. Send the bytes directly to PUT /bookings/{id} with Authorization set to Bearer followed by one space and the configured token.
4. The gateway authenticates first. It checks header formats and content type, then looks up the booking ID and key. On a miss it verifies the digest against the raw bytes, checks existence, validates the model and saves the successful 200 result including a unique update_id. X-Replayed is false.
5. Immediately after reading the response, send the identical PUT without Authorization. The test measures completion to next HTTPX dispatch using a monotonic clock and requires at most 500 ms. Expect 401, WWW-Authenticate Bearer and only `{"detail":"Unauthorized"}`. Unexpected status, different body or a replay marker raises a HIGH RISK alert and fails the test.
6. A separate authenticated retry must return identical response bytes with X-Replayed true. Changed bytes or timestamp under an existing key produce 409, even for whitespace changes. Invalid key format, timestamp or new digest mismatch produce 400. Unknown booking returns 404, unsupported media type 415 and invalid JSON or schema 422. Errors use a JSON detail field.

## Why authenticate first

A cached success contains protected guest details. Anyone who obtains the request body and timestamp can recompute the digest. Returning a cache hit before checking the credential would let that caller read the result even after losing access. Checking conflicts first could also disclose which requests exist. Every PUT therefore passes the same credential check before any lookup. The key identifies a retry and carries no authority.

This local mock has one principal with access to every booking, one event loop, plaintext loopback HTTP and process-lifetime memory storage. Restarting clears all entries. The timestamp distinguishes operations and has no freshness cutoff. A multi-user deployment would also require per-booking authorization before lookup, principal-scoped keys, bounded retention and atomic shared storage.

## Traceability

| Requirement | Implementation and evidence in tests/test_bookings.py |
|---|---|
| 1-2 Creation and ID extraction | server.create, test_create and booking fixture |
| 3 Authenticated PUT | Client.put, test_authenticated_update |
| 4 Timestamp and SHA-256 | Update.prepare, test_authenticated_update |
| 5 Exact replay within 500 ms | test_unauthenticated_replay, audit.log gap_ms |
| 6 Authentication order | test_unauthenticated_replay, test_conflict, test_invalid_key |
| 7 High-risk reporting | reporting.check_denial, test_detector with synthetic 200 and leaking 401 |
| 8 Retry and negative cases | test_authenticated_retry, test_conflict, test_invalid_key, test_unknown, test_malformed |
| 9 Audit evidence | reporting.start and record, request UUID, booking ID, timestamps, first 12 hex digits of hashed key, status and latency |

## Verified run on 18 December 2026

Python 3.12.1 on Windows. Pytest reported **11 passed in 0.62s** with zero failures, errors or skips. The authenticated PUT returned 200 and the token-free replay returned 401 after a dispatch gap of 0.139 ms. Both used key fingerprint a05319c1a0d7. No protected content appeared in the denial. Two of the 11 cases exercise the detector with synthetic responses. See reports/results.xml and reports/audit.log for the latest run.
