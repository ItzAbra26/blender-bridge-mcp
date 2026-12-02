"""Client for the Blender Bridge add-on (newline-delimited JSON over a localhost socket)."""
from __future__ import annotations

import json
import socket
from typing import Any

from . import config


class BridgeError(RuntimeError):
    """Blender is not reachable or refused the request."""


NOT_CONNECTED = ("Blender is not connected. Open Blender, press N in the 3D viewport, "
                 "open the 'Bridge' tab and click 'Connect'.")


def read_connection() -> dict:
    try:
        return json.loads(config.CONNECTION_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise BridgeError(NOT_CONNECTED) from None


def send(command: str, args: dict | None = None, timeout: float = 120) -> dict[str, Any]:
    """Send one command to the live Blender session and return its JSON reply."""
    conn = read_connection()
    request = {"token": conn["token"], "command": command, "args": args or {}, "timeout": timeout}
    try:
        sock = socket.create_connection(("127.0.0.1", conn["port"]), timeout=10)
    except OSError:
        raise BridgeError("The bridge port is not answering - was Blender closed? "
                          "Click 'Connect' in the Bridge tab again.") from None
    with sock:
        sock.settimeout(timeout + 15)
        sock.sendall(json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n")
        buf = bytearray()
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    if not buf:
        raise BridgeError("Blender closed the connection without answering")
    return json.loads(bytes(buf).decode("utf-8"))


def is_connected() -> bool:
    try:
        return bool(send("ping", timeout=5).get("ok"))
    except BridgeError:
        return False
