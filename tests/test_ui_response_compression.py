from __future__ import annotations

import gzip
import io
import json
from email.message import Message
from unittest.mock import Mock

from app.ui_shell import JSON_GZIP_MIN_BYTES, UiRequestHandler


def _render_json(payload: dict[str, object], *, accept_encoding: str = "") -> tuple[bytes, dict[str, str]]:
    handler = object.__new__(UiRequestHandler)
    handler.headers = Message()
    if accept_encoding:
        handler.headers["Accept-Encoding"] = accept_encoding
    handler.wfile = io.BytesIO()
    handler.send_response = Mock()
    response_headers: dict[str, str] = {}
    handler.send_header = lambda key, value: response_headers.__setitem__(key, value)
    handler.end_headers = Mock()

    handler._json(200, payload)
    return handler.wfile.getvalue(), response_headers


def test_large_json_uses_gzip_when_client_accepts_it() -> None:
    payload = {"status": "ok", "result": {"rows": ["x" * JSON_GZIP_MIN_BYTES]}}

    body, headers = _render_json(payload, accept_encoding="br, gzip")

    assert headers["Content-Encoding"] == "gzip"
    assert headers["Vary"] == "Accept-Encoding"
    assert int(headers["Content-Length"]) == len(body)
    assert json.loads(gzip.decompress(body)) == payload


def test_gzip_quality_zero_keeps_json_uncompressed() -> None:
    payload = {"status": "ok", "result": {"rows": ["x" * JSON_GZIP_MIN_BYTES]}}

    body, headers = _render_json(payload, accept_encoding="gzip;q=0, br")

    assert "Content-Encoding" not in headers
    assert json.loads(body) == payload


def test_explicit_gzip_rejection_overrides_wildcard() -> None:
    payload = {"status": "ok", "result": {"rows": ["x" * JSON_GZIP_MIN_BYTES]}}

    body, headers = _render_json(payload, accept_encoding="gzip;q=0, *;q=1")

    assert "Content-Encoding" not in headers
    assert json.loads(body) == payload


def test_small_json_stays_uncompressed() -> None:
    payload = {"status": "ok", "result": {}}

    body, headers = _render_json(payload, accept_encoding="gzip")

    assert "Content-Encoding" not in headers
    assert json.loads(body) == payload
