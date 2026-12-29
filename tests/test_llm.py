"""Send a real request through the SDK to a local server, to pin down what goes on the wire."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import anthropic
import pytest

from ci_medic.agent import SYSTEM, TOOLS
from ci_medic.llm import ClaudeModel, ModelError, cost
from ci_medic.models import Usage

RESPONSE = {
    "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
    "content": [{"type": "tool_use", "id": "toolu_1", "name": "list_files", "input": {}}],
    "stop_reason": "tool_use", "stop_sequence": None,
    "usage": {
        "input_tokens": 1000, "output_tokens": 100,
        "cache_creation_input_tokens": 2000, "cache_read_input_tokens": 10_000,
    },
}  # fmt: skip


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        status, requests = 200, []

        def do_POST(self):
            body = self.rfile.read(int(self.headers["content-length"]))
            Handler.requests.append((dict(self.headers), json.loads(body)))
            data = json.dumps(RESPONSE if Handler.status == 200 else {"error": {}}).encode()
            self.send_response(Handler.status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd, Handler
    httpd.shutdown()
    httpd.server_close()


def _model(httpd):
    http = anthropic.DefaultHttpxClient(trust_env=False)
    url = f"http://127.0.0.1:{httpd.server_port}"
    client = anthropic.Anthropic(api_key="test", base_url=url, max_retries=0, http_client=http)
    return ClaudeModel(client=client)


def test_request_and_response(server):
    httpd, handler = server
    turn = _model(httpd).step(SYSTEM, TOOLS, [{"role": "user", "content": "hi"}])
    headers, body = handler.requests[-1]
    assert body["model"] == "claude-opus-5-6"
    assert body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "medium"}
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["tools"] == TOOLS
    sent = {k.lower(): v for k, v in headers.items()}
    assert "server-side-fallback-2026-07-01" in sent["anthropic-beta"]
    assert turn.stop_reason == "tool_use"
    assert [c.name for c in turn.tool_calls] == ["list_files"]
    assert turn.usage.cost_usd == pytest.approx(0.004 + 0.002 + 0.010 + 0.002)


def test_api_errors_become_model_errors(server):
    httpd, handler = server
    handler.status = 401
    with pytest.raises(ModelError, match="credentials"):
        _model(httpd).step(SYSTEM, TOOLS, [{"role": "user", "content": "hi"}])


def test_an_unknown_model_is_priced_high():
    usage = Usage(input_tokens=1_000_000)
    assert cost("something-new", usage) == 5.0
