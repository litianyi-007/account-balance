"""Realtime multiplayer collaboration over a small JSON/TCP protocol.

Protocol (newline-delimited JSON messages):

  client -> server
      {"op": "hello", "client_id": "c1"}
      {"op": "set",   "client_id": "c1", "cell": "A1", "value": "42", "version": 3}

  server -> client
      {"op": "welcome", "client_id": "c1", "version": 3,
       "snapshot": {"sheets": [...workbook dict...]}}
      {"op": "update",  "cell": "A1", "value": "42", "version": 4, "by": "c1"}
      {"op": "reject",  "reason": "stale-version", "current_version": 4}
      {"op": "error",   "message": "..."}

Conflict resolution is last-write-wins guarded by a per-document version:
a `set` carrying a stale version is rejected so clients can resync.
"""

from __future__ import annotations

import json
import socket
import threading
from typing import Any, Callable, Dict, List, Optional

from .model import Workbook

MAX_MESSAGE_BYTES = 1 << 20  # 1 MiB


class CollabError(Exception):
    pass


class CollabServer:
    def __init__(self, workbook: Optional[Workbook] = None, host: str = "127.0.0.1",
                 port: int = 0) -> None:
        self.host = host
        self.port = port
        self.workbook = workbook or Workbook()
        self._version = self.workbook.version
        self._lock = threading.RLock()
        self._clients: Dict[str, socket.socket] = {}
        self._client_ids: Dict[socket.socket, str] = {}
        self._listener: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self.on_event: Optional[Callable[[Dict[str, Any]], None]] = None

    # -- lifecycle -------------------------------------------------------------

    def start(self) -> "CollabServer":
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind((self.host, self.port))
        self.port = self._listener.getsockname()[1]
        self._listener.listen(16)
        self._running = True
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._running = False
        with self._lock:
            for sock in list(self._clients.values()):
                try:
                    sock.close()
                except OSError:
                    pass
            self._clients.clear()
            self._client_ids.clear()
        if self._listener is not None:
            try:
                self._listener.close()
            except OSError:
                pass

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    @property
    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    # -- networking ---------------------------------------------------------------

    def _accept_loop(self) -> None:
        while self._running:
            try:
                conn, _addr = self._listener.accept()
            except OSError:
                break
            thread = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
            thread.start()

    def _handle_client(self, conn: socket.socket) -> None:
        client_id = ""
        buffer = b""
        try:
            conn.settimeout(0.5)
            while self._running:
                try:
                    chunk = conn.recv(65536)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                buffer += chunk
                if len(buffer) > MAX_MESSAGE_BYTES:
                    self._send(conn, {"op": "error", "message": "message too large"})
                    break
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        self._send(conn, {"op": "error", "message": "bad json"})
                        continue
                    if not isinstance(msg, dict) or "op" not in msg:
                        self._send(conn, {"op": "error", "message": "missing op"})
                        continue
                    if msg["op"] == "hello":
                        client_id = str(msg.get("client_id", "")) or f"anon-{id(conn)}"
                        with self._lock:
                            self._clients[client_id] = conn
                            self._client_ids[conn] = client_id
                        self._send(conn, {
                            "op": "welcome",
                            "client_id": client_id,
                            "version": self._version,
                            "snapshot": self.workbook.to_dict(),
                        })
                    elif msg["op"] == "set":
                        self._apply_set(conn, client_id, msg)
                    elif msg["op"] == "ping":
                        self._send(conn, {"op": "pong", "version": self._version})
                    else:
                        self._send(conn, {"op": "error", "message": f"unknown op {msg['op']!r}"})
        finally:
            with self._lock:
                if conn in self._client_ids:
                    cid = self._client_ids.pop(conn)
                    self._clients.pop(cid, None)
            try:
                conn.close()
            except OSError:
                pass

    # -- document ops ---------------------------------------------------------------

    def _apply_set(self, conn: socket.socket, client_id: str, msg: Dict[str, Any]) -> None:
        cell = str(msg.get("cell", ""))
        value = msg.get("value")
        version = msg.get("version")
        with self._lock:
            if version is not None and version != self._version:
                self._send(conn, {
                    "op": "reject",
                    "reason": "stale-version",
                    "current_version": self._version,
                })
                return
            try:
                self.workbook.active.set_by_name(cell, value)
                self.workbook.recalc()
            except (KeyError, ValueError) as e:
                self._send(conn, {"op": "error", "message": f"bad cell {cell!r}: {e}"})
                return
            self._version += 1
            update = {
                "op": "update",
                "cell": cell,
                "value": value,
                "version": self._version,
                "by": client_id,
            }
            self._broadcast(update, exclude=conn)
        if self.on_event:
            self.on_event(update)

    def _broadcast(self, msg: Dict[str, Any], exclude: Optional[socket.socket]) -> None:
        for sock in list(self._clients.values()):
            if sock is exclude:
                continue
            self._send(sock, msg)

    @staticmethod
    def _send(conn: socket.socket, msg: Dict[str, Any]) -> None:
        try:
            conn.sendall((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

class CollabClient:
    def __init__(self, host: str, port: int, client_id: str) -> None:
        self.host = host
        self.port = port
        self.client_id = client_id
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._lock = threading.RLock()
        self.version: int = -1
        self.workbook: Optional[Workbook] = None
        self.on_update: Optional[Callable[[Dict[str, Any]], None]] = None
        self.on_welcome: Optional[Callable[[Dict[str, Any]], None]] = None

    def connect(self, timeout: float = 5.0) -> "CollabClient":
        sock = socket.create_connection((self.host, self.port), timeout=timeout)
        self._sock = sock
        self._running = True
        self._thread = threading.Thread(target=self._recv_loop, daemon=True)
        self._thread.start()
        self.send({"op": "hello", "client_id": self.client_id})
        return self

    def disconnect(self) -> None:
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass

    def send(self, msg: Dict[str, Any]) -> None:
        if self._sock is None:
            raise CollabError("not connected")
        try:
            self._sock.sendall((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError as e:
            raise CollabError(f"send failed: {e}") from e

    def set_cell(self, cell: str, value: Any) -> None:
        with self._lock:
            version = self.version
        self.send({"op": "set", "client_id": self.client_id,
                   "cell": cell, "value": value, "version": version})

    def _recv_loop(self) -> None:
        buffer = b""
        while self._running and self._sock is not None:
            try:
                chunk = self._sock.recv(65536)
            except OSError:
                break
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                self._handle(msg)
        self._running = False

    def _handle(self, msg: Dict[str, Any]) -> None:
        op = msg.get("op")
        if op == "welcome":
            with self._lock:
                self.version = int(msg.get("version", -1))
                self.workbook = Workbook.from_dict(msg.get("snapshot") or {})
            if self.on_welcome:
                self.on_welcome(msg)
        elif op == "update":
            with self._lock:
                self.version = int(msg.get("version", self.version))
                if self.workbook is not None:
                    self.workbook.active.set_by_name(msg["cell"], msg["value"])
            if self.on_update:
                self.on_update(msg)
        elif op == "reject":
            with self._lock:
                self.version = int(msg.get("current_version", self.version))
            if self.on_update:
                self.on_update(msg)
        elif op == "pong":
            if self.on_update:
                self.on_update(msg)
        # error: ignored (callers may hook via on_update)
