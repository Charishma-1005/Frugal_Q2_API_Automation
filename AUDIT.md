# Q2 independent verification | 18 December 2026

**Pass for the supplied Q2 requirements on the controlled local gateway.** No authentication bypass or protected response body was observed. Scope covers the requirements supplied in the conversation. No external service was tested.

## Execution evidence

Windows, Python 3.12.1, pytest 9.2.0. Uvicorn ran on 127.0.0.1:57007 during the suite. The fixture shuts it down on teardown. The original 11 cases and three additional audit cases passed. [JUnit](reports/results.xml) records 14 tests, 0 errors, 0 failures, 0 skipped, 0.665 seconds at 11:55:41 IST. Three cases simulate detector inputs. The other 11 use live HTTP. Dependency consistency passed. The configured token was absent from both generated files.

[Audit log](reports/audit.log) records POST 201 for booking d85a68f39e3e43d5a381a2aa02d9c9c5, authenticated PUT 200 and unauthenticated PUT 401. Both PUTs used fingerprint 4e136d1cfb0b and timestamp 2026-12-18T11:55:42.142108+05:30. The additional test compared the complete keys and bodies in memory.

The replay reached the server in **0.732 ms** from first response body completion to receipt of the full replay body. The test used a shared monotonic clock and a temporary ASGI observer that forwarded the body unchanged. The original test independently measured **0.513 ms** to client dispatch on a separate booking.

The HIGH RISK entry between BEGIN SYNTHETIC and END SYNTHETIC comes from an injected HTTP 200 passed to the real detector. The test verified a CRITICAL log record and an assertion failure. No live unauthenticated PUT returned 200.

## Requirements traceability

| Requirement | Evidence | Result |
|---|---|---|
| 1. Validate POST and generate ID | test_create verifies 201, UUIDv4 and fields. test_malformed verifies 422. | Pass |
| 2. Extract response ID | test_received_replay reads JSON id and verifies both received paths. | Pass |
| 3. Authenticated update | test_authenticated_update and test_received_replay verify 200, returned ID, fields and stored state. | Pass |
| 4. Runtime SHA-256 | test_received_replay recomputes SHA-256 over 28 received UTF-8 bytes, LF and timestamp. Checks sorted compact JSON, UTC+05:30, current clock bounds and fresh key for same payload. | Pass |
| 5. Identical replay within 500 ms | test_received_replay compares method, path, bytes, key and timestamp, and confirms Authorization present then absent. | Pass |
| 6. Authentication before cache | gateway/server.py calls authenticate before membership check. test_cache_order_and_mutation observes zero membership checks for missing and wrong tokens, then a lookup for valid auth. | Pass |
| 7. High-risk detection | test_synthetic_alert verifies logging and failure on 200. test_detector also covers 401 with protected body. | Pass |
| 8. Retry and negative cases | test_authenticated_retry verifies same response and replay marker. test_conflict and test_cache_order_and_mutation verify 409 for whitespace and nights changes with reused key, preserving state. test_invalid_key verifies 400, test_unknown 404 and malformed POST/PUT 422. | Pass |
| 9. Reporting | gateway/reporting.py and audit.log include request and booking IDs, time, key fingerprint, status and duration. | Pass |
| Architecture and instructions | Separate server, client, models, security, reporting and tests. README documents sequence and rules. Environment template, ignore rules and pinned dependencies present. | Pass |

A digest is reproducible from the body and timestamp. It cannot establish identity. A cache hit before authentication could disclose the prior success response, while a conflict could disclose prior activity.

## Limitations

The mock uses one principal and process-local unbounded storage. It has no timestamp expiry. The detector requires an exact 401 body and checks X-Replayed. It can flag harmless JSON formatting changes and does not inspect arbitrary headers for protected fields. These are coverage limits for deployment beyond this assessment.

## Reproduce in PowerShell

From the project root with the configured environment, run the following commands. For a fresh environment follow [README](README.md) first. Allow loopback access. Each run replaces both evidence files and generates fresh IDs, timestamps and timings.

```powershell
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m pytest -q --tb=short
Get-Content reports/audit.log | Select-String 'gap_ms|SYNTHETIC|HIGH RISK'
([xml](Get-Content reports/results.xml -Raw)).testsuites.testsuite | Select-Object tests,errors,failures,skipped,time
```
