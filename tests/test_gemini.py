"""Real requests through Google's SDK to a local server that answers from a script."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from google import genai
from google.genai import types

from ci_medic.agent import SYSTEM, TOOLS, Healer
from ci_medic.config import Limits
from ci_medic.gemini import GeminiModel
from ci_medic.llm import INVALID_TURN, ModelError, RateLimited, Unavailable, make_model
from ci_medic.models import Outcome
from tests.test_agent import FakeSandbox

HELLO = [{"role": "user", "content": "hi"}]


def answer(*parts, finish="STOP"):
    return 200, {
        "candidates": [
            {"content": {"role": "model", "parts": list(parts)}, "finishReason": finish}
        ],
        "usageMetadata": {
            "promptTokenCount": 1_000_000,
            "cachedContentTokenCount": 500_000,
            "candidatesTokenCount": 60_000,
            "thoughtsTokenCount": 40_000,
        },
    }


def call(name, id=None, **args):
    function_call = {"name": name, "args": args} | ({"id": id} if id else {})
    return {"functionCall": function_call, "thoughtSignature": "c2ln"}


def refusal(quota_id, value="20", delay="7s"):
    details = [
        {
            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
            "violations": [{"quotaId": quota_id, "quotaValue": value}],
        },
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay},
    ]
    error = {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota", "details": details}
    return 429, {"error": error}


PER_MINUTE = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
PER_DAY = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"


@pytest.fixture
def gemini():
    script, requests, waits = [], [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            status, body = script.pop(0)
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    client = genai.Client(api_key="test", http_options=types.HttpOptions(base_url=url))
    model = GeminiModel("gemini-3.5-flash-lite", rpm=60_000, client=client, sleep=waits.append)
    yield model, script, requests, waits
    httpd.shutdown()
    httpd.server_close()


def test_request_and_response(gemini):
    model, script, requests, _ = gemini
    script.append(answer(call("read_file", "a", path="x.py", start_line=1.0, end_line=0)))
    turn = model.step(SYSTEM, TOOLS, HELLO)
    body = requests[0]
    assert body["systemInstruction"]["parts"][0]["text"] == SYSTEM
    assert body["generationConfig"]["thinkingConfig"] == {"thinking_level": "MEDIUM"}
    declared = body["tools"][0]["functionDeclarations"]
    assert [d["name"] for d in declared] == [t["name"] for t in TOOLS]
    assert turn.stop_reason == "tool_use"
    assert turn.tool_calls[0].input == {"path": "x.py", "start_line": 1, "end_line": 0}
    assert type(turn.tool_calls[0].input["start_line"]) is int
    assert turn.usage.input_tokens == 500_000 and turn.usage.output_tokens == 100_000
    assert turn.usage.cost_usd == pytest.approx(0.15 + 0.015 + 0.25)


def test_a_whole_repair(gemini, tmp_path):
    (tmp_path / "app.py").write_text("x = 'bad'\n")
    (tmp_path / "test_app.py").write_text("")
    model, script, requests, _ = gemini
    script += [
        answer(call("list_files"), call("search", text="bad")),
        answer({"text": "I will fix it."}),
        answer(call("edit_file", "e", path="app.py", old_text="bad", new_text="good")),
        answer(call("submit", "s", root_cause="a", summary="b")),
    ]
    result = Healer(model, FakeSandbox(), Limits(max_cost_usd=9)).heal(tmp_path)
    assert result.outcome is Outcome.HEALED
    # Both results go back in one turn, matched by name and id, after the untouched model turn.
    _, model_turn, results = requests[1]["contents"]
    assert [p["thoughtSignature"] for p in model_turn["parts"]] == ["c2ln", "c2ln"]
    sent = [p["functionCall"] for p in model_turn["parts"]]
    returned = [p["functionResponse"] for p in results["parts"]]
    assert [(r["name"], r["id"]) for r in returned] == [(c["name"], c["id"]) for c in sent]
    assert returned[0]["id"] != returned[1]["id"]


def test_a_per_minute_limit_is_waited_out(gemini):
    model, script, _, waits = gemini
    script += [refusal(PER_MINUTE), (503, {"error": {}}), answer({"text": "ok"})]
    assert model.step(SYSTEM, TOOLS, HELLO).stop_reason == "end_turn"
    assert 7.0 in waits and 10.0 in waits


def test_a_daily_limit_stops_at_once(gemini):
    model, script, requests, _ = gemini
    script.append(refusal(PER_DAY))
    with pytest.raises(RateLimited, match="20 requests"):
        model.step(SYSTEM, TOOLS, HELLO)
    assert len(requests) == 1


def test_a_model_without_a_free_tier_is_named(gemini):
    model, script, _, _ = gemini
    script.append(refusal(PER_DAY, value="0"))
    with pytest.raises(ModelError, match="not available on the free tier"):
        model.step(SYSTEM, TOOLS, HELLO)


def test_a_lasting_overload_is_not_blamed_on_the_model(gemini, tmp_path):
    (tmp_path / "app.py").write_text("bad")
    (tmp_path / "test_app.py").write_text("")
    model, script, requests, waits = gemini
    script += [(503, {"error": {}})] * 9
    result = Healer(model, FakeSandbox()).heal(tmp_path)
    assert result.unavailable and not result.rate_limited
    assert len(requests) == 9 and max(waits) <= 90
    with pytest.raises(Unavailable):
        script += [(503, {"error": {}})] * 9
        model.step(SYSTEM, TOOLS, HELLO)


def test_other_errors_are_not_retried(gemini):
    model, script, requests, _ = gemini
    script.append((400, {"error": {"code": 400, "message": "API key not valid"}}))
    with pytest.raises(ModelError, match="API key not valid"):
        model.step(SYSTEM, TOOLS, HELLO)
    assert len(requests) == 1


@pytest.mark.parametrize(
    "reply, stop",
    [
        (answer(finish="MALFORMED_FUNCTION_CALL"), INVALID_TURN),
        (answer(), INVALID_TURN),
        (answer({"text": "x"}, finish="MAX_TOKENS"), "max_tokens"),
        (answer(finish="SAFETY"), "safety"),
    ],
)
def test_unfinished_turns_carry_no_calls(gemini, reply, stop):
    model, script, _, _ = gemini
    script.append(reply)
    turn = model.step(SYSTEM, TOOLS, HELLO)
    assert (turn.stop_reason, turn.tool_calls) == (stop, ())


def test_choosing_a_model(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="aistudio.google.com"):
        make_model("gemini-3.5-flash-lite", "medium", 12)
    with pytest.raises(ValueError, match="unknown model"):
        make_model("other-1", "medium", 12)
