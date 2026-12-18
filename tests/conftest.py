import os
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from gateway.client import Client
from gateway.reporting import record, start
from gateway.server import app


@pytest.fixture(scope="session")
def api():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", int(os.getenv("BOOKING_PORT", "0"))))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    pytest.fail("Gateway failed to start")
                time.sleep(0.01)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False,
                              event_hooks={"request": [start], "response": [record]}) as http:
                yield Client(http)
        finally:
            server.should_exit = True
            thread.join(5)
            assert not thread.is_alive()
