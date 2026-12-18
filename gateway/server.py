from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .models import Booking
from .security import authenticate, digest, validate_headers

app = FastAPI()
bookings = {}
cache = {}


@app.middleware("http")
async def correlate(request, call_next):
    response = await call_next(request)
    response.headers["X-Request-ID"] = uuid4().hex
    return response


async def read_json(request):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected application/json")
    return await request.body()


def parse(body):
    try:
        return Booking.model_validate_json(body).model_dump()
    except ValidationError:
        raise HTTPException(422, "Invalid booking") from None


@app.post("/bookings", status_code=201)
async def create(request: Request):
    booking = parse(await read_json(request))
    booking_id = uuid4().hex
    bookings[booking_id] = booking
    return {"id": booking_id, **booking}


@app.put("/bookings/{booking_id}")
async def update(booking_id: str, request: Request):
    headers = request.headers
    authenticate(headers.get("authorization", ""))
    key = headers.get("x-idempotency-key", "")
    stamp = headers.get("x-idempotency-timestamp", "")
    validate_headers(key, stamp)
    body = await read_json(request)

    # Single event loop. Keep lookup, mutation and cache insertion free of awaits.
    scope = (booking_id, key)
    if scope in cache:
        original, original_stamp, result = cache[scope]
        if body != original or stamp != original_stamp:
            raise HTTPException(409, "Key reuse conflict")
        return JSONResponse(result, headers={"X-Replayed": "true"})

    if digest(body, stamp) != key:
        raise HTTPException(400, "Key mismatch")
    if booking_id not in bookings:
        raise HTTPException(404, "Booking not found")
    booking = parse(body)
    bookings[booking_id] = booking
    result = {"id": booking_id, "update_id": uuid4().hex, **booking}
    cache[scope] = body, stamp, result
    return JSONResponse(result, headers={"X-Replayed": "false"})
