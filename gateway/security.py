import hmac
import os
import re
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from dotenv import load_dotenv
from fastapi import HTTPException

load_dotenv()
TOKEN = os.getenv("BOOKING_TOKEN", "")
if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", TOKEN):
    raise RuntimeError("Configure BOOKING_TOKEN with 32-128 URL-safe characters")

IST = timezone(timedelta(hours=5, minutes=30))


def timestamp():
    return datetime.now(IST).isoformat(timespec="microseconds")


def digest(body: bytes, stamp: str):
    return sha256(body + b"\n" + stamp.encode("utf-8")).hexdigest()


def authenticate(header):
    if not hmac.compare_digest(header.encode(), f"Bearer {TOKEN}".encode()):
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})


def validate_headers(key, stamp):
    try:
        dt = datetime.fromisoformat(stamp)
        valid = (dt.utcoffset() == IST.utcoffset(None)
                 and dt.isoformat(timespec="microseconds") == stamp)
    except ValueError:
        valid = False
    if not valid or not re.fullmatch("[0-9a-f]{64}", key):
        raise HTTPException(400, "Invalid key or timestamp")
