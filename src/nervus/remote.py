"""Remote control: a small HTTP interface (JSON), so test automation drives a Nervus session as it drives INCA or
CANape through ASAP3 or MCD-3. Start it from the Calibration window (*Remote…*), or around your own object::

    server = RemoteServer(handler)            # 127.0.0.1, a free port, a new token
    print(server.url, server.token)

From the test bench (any language; here Python's standard library)::

    import json, urllib.request
    def call(method, path, body=None):
        req = urllib.request.Request(url + path, method=method, data=json.dumps(body).encode() if body else None,
                                     headers={"Authorization": f"Bearer {token}"})
        return json.load(urllib.request.urlopen(req))
    call("GET", "/api/characteristics/ECU_P.Kp")             # {"name": "ECU_P.Kp", "value": 0.8}
    call("PUT", "/api/characteristics/ECU_P.Kp", {"value": 0.9})

The paths (every answer is JSON; an error is ``{"error": "..."}`` with status 400, 403 or 404):

=========================================  ==========================================================================
``GET /api/status``                         connected or not, the target, the A2L file, recording or not
``GET /api/characteristics``                the characteristics' names
``GET /api/characteristics/<name>``         its value (a number, a list, or rows)
``PUT /api/characteristics/<name>``         ``{"value": 0.9}``, ``{"value": 12, "row": 1, "column": 2}`` or
                                            ``{"values": [...]}``: written with the window's checks
``GET /api/measurements``                   the measurements' names, and which are measured
``PUT /api/measurements``                   ``{"names": [...]}``: measure these
``GET /api/measurements/<name>``            its latest value
``POST /api/recording``                     ``{"on": true}`` to start; ``{"on": false, "path": "run.mf4"}`` to stop
                                            and save
=========================================  ==========================================================================

It listens on this computer only (127.0.0.1) unless told otherwise, and every request needs the token, so a web page
or another user cannot use it. Writes follow the same rules as in the window: *Allow writes* must be ticked there
(the remote side cannot tick it), the A2L limits hold, and a step of more than a quarter of the range is refused.
"""

from __future__ import annotations

import hmac
import json
import secrets
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol
from urllib.parse import unquote


class Handler(Protocol):
    def status(self) -> dict[str, Any]: ...
    def characteristics(self) -> list[str]: ...
    def read(self, name: str) -> Any: ...
    def write(self, name: str, body: dict[str, Any]) -> Any: ...
    def measurements(self) -> dict[str, Any]: ...
    def measure(self, names: list[str]) -> list[str]: ...
    def value(self, name: str) -> float | None: ...
    def record(self, on: bool, path: str | None) -> dict[str, Any]: ...


class RemoteError(Exception):
    """An error to answer with: *status* 400 (a wrong request), 403 (refused) or 404 (no such name)."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def dispatch(handler: Handler, method: str, path: str, body: dict[str, Any]) -> Any:
    """The answer to one request (raises :class:`RemoteError`)."""
    parts = [unquote(p) for p in path.split("?", 1)[0].strip("/").split("/")]
    if parts[:1] != ["api"]:
        raise RemoteError("not found", 404)
    route = parts[1:]
    try:
        if route == ["status"] and method == "GET":
            return handler.status()
        if route == ["characteristics"] and method == "GET":
            return handler.characteristics()
        if len(route) == 2 and route[0] == "characteristics":
            if method == "GET":
                return {"name": route[1], "value": handler.read(route[1])}
            if method == "PUT":
                return {"name": route[1], "value": handler.write(route[1], body)}
        if route == ["measurements"]:
            if method == "GET":
                return handler.measurements()
            if method == "PUT":
                names = body.get("names")
                if not isinstance(names, list):
                    raise RemoteError('send {"names": [...]}')
                return {"measured": handler.measure([str(n) for n in names])}
        if len(route) == 2 and route[0] == "measurements" and method == "GET":
            return {"name": route[1], "value": handler.value(route[1])}
        if route == ["recording"] and method == "POST":
            if "on" not in body:
                raise RemoteError('send {"on": true} or {"on": false, "path": "run.mf4"}')
            save = body.get("path")
            return handler.record(bool(body["on"]), str(save) if save else None)
    except KeyError as exc:
        raise RemoteError(f"no such name: {exc.args[0] if exc.args else ''}", 404) from exc
    except PermissionError as exc:
        raise RemoteError(str(exc) or "refused", 403) from exc
    except (ValueError, TypeError, RuntimeError) as exc:
        raise RemoteError(str(exc)) from exc
    raise RemoteError(f"{method} {path}: not a known request", 404)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        # HTTPServer looks up this computer's DNS name here, which can take half a minute on a slow network
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name, self.server_port = str(host), int(port)


class RemoteServer:
    """The HTTP server around a *handler* (see the module docs), in a thread of its own. *host* ``0.0.0.0`` lets
    other computers in; the default is this computer only."""

    def __init__(self, handler: Handler, host: str = "127.0.0.1", port: int = 0, token: str | None = None) -> None:
        self.handler = handler
        self.token = token or secrets.token_urlsafe(16)
        self.requests = 0
        outer = self

        class _Http(BaseHTTPRequestHandler):
            def log_message(self, *_args: Any) -> None:  # quiet: no lines on the console for every request
                pass

            def _answer(self, status: int, data: Any) -> None:
                raw = json.dumps(data).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _handle(self) -> None:
                given = self.headers.get("Authorization", "")
                if not hmac.compare_digest(given.encode(), f"Bearer {outer.token}".encode()):
                    self._answer(401, {"error": "a token is needed: Authorization: Bearer <token>"})
                    return
                length = int(self.headers.get("Content-Length") or 0)
                body: Any = {}
                if length:
                    try:
                        body = json.loads(self.rfile.read(length).decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        self._answer(400, {"error": "the body is not JSON"})
                        return
                if not isinstance(body, dict):
                    self._answer(400, {"error": "the body must be a JSON object"})
                    return
                outer.requests += 1
                try:
                    self._answer(200, dispatch(outer.handler, self.command, self.path, body))
                except RemoteError as exc:
                    self._answer(exc.status, {"error": str(exc)})
                except Exception as exc:  # an error inside Nervus: answered, the server keeps running
                    self._answer(500, {"error": f"{type(exc).__name__}: {exc}"})

            do_GET = do_PUT = do_POST = _handle  # noqa: N815

        self._server = _Server((host, port), _Http)
        self.host, self.port = host, int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, name="nervus-remote", daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
