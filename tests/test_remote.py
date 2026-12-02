"""The remote-control HTTP interface, around a handler without Qt."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

import pytest

from nervus.remote import RemoteServer


class Bench:
    def __init__(self) -> None:
        self.values: dict[str, Any] = {"Kp": 0.8, "map": [[1, 2], [3, 4]]}
        self.measured: list[str] = []
        self.on = False

    def status(self) -> dict[str, Any]:
        return {"connected": True, "recording": self.on}

    def characteristics(self) -> list[str]:
        return sorted(self.values)

    def read(self, name: str) -> Any:
        return self.values[name]

    def write(self, name: str, body: dict[str, Any]) -> Any:
        if float(body["value"]) > 10:
            raise PermissionError("outside the allowed range")
        self.values[name] = float(body["value"])
        return self.values[name]

    def measurements(self) -> dict[str, Any]:
        return {"names": ["rpm"], "measured": self.measured}

    def measure(self, names: list[str]) -> list[str]:
        self.measured = names
        return names

    def value(self, name: str) -> float | None:
        return {"rpm": 2000.0}[name]

    def record(self, on: bool, path: str | None) -> dict[str, Any]:
        self.on = on
        return {"recording": on, "saved": path}


def _call(server: RemoteServer, method: str, path: str, body: Any = None, token: str | None = None) -> Any:
    req = urllib.request.Request(server.url + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token or server.token}"})  # fmt: skip
    with urllib.request.urlopen(req, timeout=5) as answer:
        return json.load(answer)


def test_reading_writing_and_recording() -> None:
    bench = Bench()
    server = RemoteServer(bench)
    try:
        assert server.host == "127.0.0.1" and _call(server, "GET", "/api/status") == {"connected": True,
                                                                                         "recording": False}  # fmt: skip
        assert _call(server, "GET", "/api/characteristics") == ["Kp", "map"]
        assert _call(server, "GET", "/api/characteristics/Kp") == {"name": "Kp", "value": 0.8}
        assert _call(server, "PUT", "/api/characteristics/Kp", {"value": 0.9})["value"] == 0.9
        assert _call(server, "PUT", "/api/measurements", {"names": ["rpm"]}) == {"measured": ["rpm"]}
        assert _call(server, "GET", "/api/measurements/rpm") == {"name": "rpm", "value": 2000.0}
        assert _call(server, "POST", "/api/recording", {"on": True})["recording"] and bench.on
        with pytest.raises(urllib.error.HTTPError) as refused:
            _call(server, "PUT", "/api/characteristics/Kp", {"value": 99})
        assert refused.value.code == 403 and "allowed range" in json.load(refused.value)["error"]
        with pytest.raises(urllib.error.HTTPError) as missing:
            _call(server, "GET", "/api/characteristics/nothing")
        assert missing.value.code == 404
        with pytest.raises(urllib.error.HTTPError) as no_token:
            _call(server, "GET", "/api/status", token="guess")
        assert no_token.value.code == 401
        with pytest.raises(urllib.error.HTTPError) as wrong:
            _call(server, "POST", "/api/recording", {})
        assert wrong.value.code == 400
    finally:
        server.close()
