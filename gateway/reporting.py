import logging
from hashlib import sha256
from time import perf_counter

from .security import timestamp

log = logging.getLogger("audit")


def start(request):
    request.extensions["started"] = perf_counter()
    request.extensions["sent_at"] = timestamp()


def record(response):
    req = response.request
    response.read()
    end = perf_counter()
    response.extensions["completed"] = end
    key = req.headers.get("X-Idempotency-Key")
    fingerprint = sha256(key.encode()).hexdigest()[:12] if key else "-"
    booking = req.url.path.split("/")[-1] if req.method == "PUT" else (
        response.json()["id"] if response.status_code == 201 else "-")
    log.info("%s %s request=%s booking=%s key_fp=%s stamp=%s status=%d elapsed_ms=%.3f replay=%s",
             req.extensions["sent_at"], req.method, response.headers.get("X-Request-ID"),
             booking, fingerprint, req.headers.get("X-Idempotency-Timestamp", "-"),
             response.status_code, (end - req.extensions["started"]) * 1000,
             response.headers.get("X-Replayed", "-"))


def check_denial(response):
    if (response.status_code != 401 or response.content != b'{"detail":"Unauthorized"}'
            or "X-Replayed" in response.headers):
        message = f"HIGH RISK: unexpected unauthenticated response ({response.status_code}), possible booking disclosure"
        log.critical(message)
        raise AssertionError(message)
