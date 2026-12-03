"""Minimal clamd client (ClamAV daemon) over TCP. No Frappe import.

Uses clamd's documented commands (clamd(8), "COMMANDS"):
  zINSTREAM  stream the file as chunks: 4-byte big-endian length + bytes,
             ended by a zero-length chunk. Reply: "stream: OK",
             "stream: <signature> FOUND" or "... ERROR".
  zVERSION   "ClamAV <version>/<database version>/<database date>"
The "z" prefix means replies end with a NUL byte.

The address comes from RECRUITMENT_CLAMAV_ADDRESS ("host:port"). Nothing is
written to disk and file contents never appear in errors or logs.
"""

import os
import socket
import struct

CHUNK = 64 * 1024
TIMEOUT_SECONDS = 120


class ScannerUnavailable(Exception):
    """clamd could not be reached or gave an unexpected reply. Retry later."""


def address():
    raw = os.environ.get("RECRUITMENT_CLAMAV_ADDRESS", "")
    host, _, port = raw.rpartition(":")
    if not host or not port.isdigit():
        raise ScannerUnavailable("scanner address not configured")
    return host, int(port)


def _connect():
    try:
        sock = socket.create_connection(address(), timeout=TIMEOUT_SECONDS)
    except OSError as exc:
        raise ScannerUnavailable(f"cannot reach scanner: {exc.__class__.__name__}") from None
    sock.settimeout(TIMEOUT_SECONDS)
    return sock


def _read_reply(sock):
    data = b""
    while not data.endswith(b"\0"):
        part = sock.recv(4096)
        if not part:
            break
        data += part
        if len(data) > 4096:
            break
    return data.rstrip(b"\0").decode("utf-8", "replace").strip()


def version():
    with _connect() as sock:
        sock.sendall(b"zVERSION\0")
        reply = _read_reply(sock)
    if not reply.startswith("ClamAV "):
        raise ScannerUnavailable("unexpected version reply")
    return reply


def parse_reply(reply):
    """("clean", None) | ("infected", signature). Raises ScannerUnavailable on errors."""
    if reply == "stream: OK":
        return "clean", None
    if reply.startswith("stream: ") and reply.endswith(" FOUND"):
        signature = reply[len("stream: "):-len(" FOUND")].strip()
        # A signature name is ClamAV's label for the threat, never file content.
        return "infected", signature[:140] or "unknown"
    raise ScannerUnavailable("scanner error: " + reply[:100])


def scan_bytes(content):
    """Scan file content with clamd. Returns parse_reply's result."""
    with _connect() as sock:
        try:
            sock.sendall(b"zINSTREAM\0")
            view = memoryview(content)
            for start in range(0, len(view), CHUNK):
                chunk = view[start:start + CHUNK]
                sock.sendall(struct.pack(">I", len(chunk)) + bytes(chunk))
            sock.sendall(struct.pack(">I", 0))
            reply = _read_reply(sock)
        except OSError as exc:
            raise ScannerUnavailable(f"scan failed: {exc.__class__.__name__}") from None
    return parse_reply(reply)
