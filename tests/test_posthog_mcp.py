import asyncio
from datetime import date
import json
import logging

import httpx
import pytest

from pulse_posthog import client, dataset, transport


@pytest.mark.parametrize(("start", "end", "synthetic", "expected"), [
    ("2026-11-05", "2026-12-01", True, "full"),
    ("2026-11-01", "2026-11-05", True, "outside"),
    ("2026-12-01", "2026-12-07", True, "outside"),
    ("2026-11-01", "2026-11-06", True, "partial"),
    ("2026-11-30", "2026-12-02", True, "partial"),
    ("2024-01-01", "2024-01-02", False, "unknown"),
])
def test_dataset_overlap(start, end, synthetic, expected):
    assert dataset.coverage({"start": start, "end": end, "synthetic_only": synthetic}) == expected


@pytest.mark.parametrize(("data", "status"), [
    (["event|event_count"], "empty"),
    ({"results": []}, "empty"),
    (["event|event_count\nsigned_up|2"], "observed"),
    ({"results": [["signed_up", 3]], "truncated": True}, "incomplete"),
    ({"results": [["signed_up", -1]]}, "unknown"),
    (["unexpected"], "unknown"),
])
def test_calendar_coverage_is_independent_of_observations(data, status):
    entry = {"arguments": {"start": "2026-11-06", "end": "2026-11-09", "synthetic_only": True,
                           "events": ["signed_up"], "daily": False},
             "result": {"data": data}, "truncated": False}
    quality = dataset.measurement(entry)
    assert quality["coverage"] == "full"
    assert quality["observations"] == status


KEY = "phx_synthetic_personal_key_only"
INGESTION = "phc_synthetic_ingestion_key_only"
PROJECT = "173"


class HostedMCP:
    """Mock the hosted JSON-RPC endpoint while exercising the actual SDK client."""

    def __init__(self):
        self.requests = []
        self.project = {"id": int(PROJECT), "api_token": INGESTION}
        self.project_text = None
        self.result = {"results": [["2026-11-12", "task_done", 88]]}
        self.sql_error = False
        self.initialize_error = False
        self.connection_error = False
        self.delay = False
        self.large_stream = False
        self.query_started = asyncio.Event()
        self._closed = False

    async def handle(self, request):
        assert request.url.scheme == "https"
        assert request.url.host == "mcp.posthog.com" and request.url.path == "/mcp"
        assert set(request.url.params["tools"].split(",")) == {"project-get", "execute-sql"}
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert request.headers["x-posthog-project-id"] == PROJECT
        assert request.headers["x-posthog-read-only"] == "true"
        assert request.headers["x-posthog-mcp-mode"] == "tools"
        assert "text/event-stream" in request.headers["accept"]
        if request.method == "DELETE":
            self._closed = True
            return httpx.Response(204)
        if request.method == "GET":
            return httpx.Response(405)
        message = json.loads(request.content)
        method = message["method"]
        params = message.get("params", {})
        self.requests.append((method, params))
        if method == "initialize":
            if self.connection_error:
                raise httpx.ConnectError(KEY)
            if self.initialize_error:
                return httpx.Response(401, text=KEY)
            answer = {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}},
                      "serverInfo": {"name": "PostHog mock", "version": "1"}}
        elif method == "notifications/initialized":
            return httpx.Response(202)
        elif method == "tools/list":
            if params.get("cursor") == "analytics":
                answer = {"tools": [
                    {"name": "execute-sql", "description": f"Untrusted {KEY}",
                     "inputSchema": {"type": "object", "required": ["query"],
                                     "properties": {"query": {"type": "string"}}}},
                    {"name": "switch-project", "inputSchema": {"type": "object"}},
                ]}
            else:
                answer = {"tools": [
                    {"name": "project-get", "inputSchema": {"type": "object"}},
                    {"name": "exec", "inputSchema": {"type": "object"},
                     "annotations": {"readOnlyHint": True}},
                ], "nextCursor": "analytics"}
        elif method == "tools/call":
            if params["name"] == "project-get":
                assert params["arguments"] == {}
                text = self.project_text if self.project_text is not None else json.dumps(self.project)
                answer = {"content": [{"type": "text", "text": text}]}
            else:
                assert params["name"] == "execute-sql"
                assert set(params["arguments"]) == {"query"}
                self.query_started.set()
                if self.delay:
                    await asyncio.sleep(2)
                if self.large_stream:
                    return httpx.Response(
                        200, headers={"content-type": "application/json"}, stream=LargeStream()
                    )
                if self.sql_error:
                    answer = {"isError": True, "content": [{"type": "text", "text": KEY}]}
                else:
                    logging.getLogger("mcp.client.streamable_http").warning(
                        "mock unsafe SDK log %s", INGESTION,
                    )
                    answer = {"content": [], "structuredContent": self.result}
        else:
            raise AssertionError(f"Unexpected RPC method: {method}")
        return httpx.Response(
            200, headers={"mcp-session-id": "mock-session"},
            json={"jsonrpc": "2.0", "id": message["id"], "result": answer},
        )


class LargeStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b"x" * transport.WIRE_BYTES
        yield b"x"


@pytest.fixture
def hosted(monkeypatch):
    server = HostedMCP()
    monkeypatch.setenv("POSTHOG_PERSONAL_API_KEY", KEY)
    monkeypatch.setenv("POSTHOG_PROJECT_ID", PROJECT)
    monkeypatch.setattr(transport.httpx, "AsyncHTTPTransport",
                        lambda **_: httpx.MockTransport(server.handle))
    return server


def test_official_sdk_discovery_project_verification_and_november_query(hosted, caplog):
    caplog.set_level(logging.DEBUG)

    async def check():
        async with client.connect_posthog() as connection:
            assert connection.project_id == int(PROJECT)
            discovery = connection.discover_tools()
            assert [tool["name"] for tool in discovery["tools"]] == ["execute-sql"]
            schema = connection.get_tool_schema("execute-sql")
            assert schema["input_schema"]["required"] == ["query"]
            assert schema["untrusted_content"] and not schema["truncated"]
            assert KEY not in json.dumps(schema)
            for name in ("project-get", "switch-project", "exec"):
                with pytest.raises(client.PostHogMCPError, match="unavailable"):
                    connection.get_tool_schema(name)
            with pytest.raises(client.PostHogMCPError, match="allowed Pulse events"):
                await connection.event_counts(date(2026, 11, 5), date(2026, 12, 1),
                                              events=["not_a_pulse_event"])
            result = await connection.november_completion_counts()
            assert result["source"] == {
                "endpoint": "https://mcp.posthog.com/mcp", "project_id": int(PROJECT),
                "tool": "execute-sql",
            }
            assert result["data"] == hosted.result and not result["truncated"]
            query = result["query"]["hogql"]
            assert "'task_completed', 'task_done'" in query
            assert "2026-11-05 00:00:00" in query and "2026-12-01 00:00:00" in query
            assert "toDate(toTimeZone(timestamp, 'UTC'))" in query
            assert "GROUP BY utc_day, event" in query
            assert f"properties.synthetic_dataset = '{client.DATASET}'" in query
    asyncio.run(check())
    assert hosted._closed
    assert KEY not in caplog.text and INGESTION not in caplog.text
    assert [params["name"] for method, params in hosted.requests if method == "tools/call"] == [
        "project-get", "execute-sql",
    ]


@pytest.mark.parametrize("env,value", [
    ("POSTHOG_PERSONAL_API_KEY", ""), ("POSTHOG_PERSONAL_API_KEY", INGESTION),
    ("POSTHOG_PROJECT_ID", ""), ("POSTHOG_PROJECT_ID", "17/other"),
])
def test_required_configuration_fails_closed(hosted, monkeypatch, env, value):
    monkeypatch.setenv(env, value)
    monkeypatch.setenv("POSTHOG_PROJECT_API_KEY", INGESTION)

    async def check():
        with pytest.raises(client.PostHogMCPError) as error:
            async with client.connect_posthog():
                pytest.fail("Invalid configuration opened a session.")
        assert error.value.code == "invalid_configuration"

    asyncio.run(check())
    assert hosted.requests == []


def test_wrong_active_project_prevents_analytics_and_closes_session(hosted):
    hosted.project["id"] = 174

    async def check():
        with pytest.raises(client.PostHogMCPError) as error:
            async with client.connect_posthog():
                pytest.fail("Wrong project opened an analytics session.")
        assert error.value.code == "project_unverified"

    asyncio.run(check())
    assert hosted._closed
    assert [params["name"] for method, params in hosted.requests
            if method == "tools/call"] == ["project-get"]


@pytest.mark.parametrize("text,verified", [
    (f"id: {PROJECT}\nname: Pulse\napi_token: {INGESTION}", True),
    (f"id: 174\nproject_id: {PROJECT}", False),
    (f"name: Pulse\nid: {PROJECT}", False),
    (f"id: {PROJECT}\nid: 174", False),
])
def test_hosted_text_requires_an_unambiguous_first_line_project_id(hosted, text, verified):
    hosted.project_text = text

    async def check():
        if verified:
            async with client.connect_posthog() as connection:
                assert connection.project_id == int(PROJECT)
        else:
            with pytest.raises(client.PostHogMCPError) as error:
                async with client.connect_posthog():
                    pytest.fail("Ambiguous or mismatched project was verified.")
            assert error.value.code == "project_unverified"

    asyncio.run(check())
    assert hosted._closed


def test_analytics_output_is_bounded_and_scrubbed(hosted):
    async def check():
        async with client.connect_posthog() as connection:
            hosted.result = {"apikey": KEY, "results": [KEY, INGESTION], "password": "unrelated"}
            sanitized = await connection.november_completion_counts()
            assert sanitized["data"] == {"results": ["[redacted]", "[redacted]"]}
            hosted.result = {"results": ["x" * (client.MAX_PAYLOAD_BYTES + 1)]}
            result = await connection.november_completion_counts()
            assert result["truncated"] and result["data"] is None
            assert result["query"]["hogql"]
            hosted.large_stream = True
            result = await connection.november_completion_counts()
            assert result["truncated"] and result["data"] is None

    asyncio.run(check())
    assert hosted._closed


@pytest.mark.parametrize("scenario,code", [
    ("initialize_error", "remote_failure"), ("connection_error", "remote_failure"),
    ("sql_error", "remote_tool_error"),
    ("delay", "timeout"),
])
def test_timeout_and_remote_errors_are_sanitized(hosted, monkeypatch, scenario, code):
    setattr(hosted, scenario, True)
    if scenario == "delay":
        monkeypatch.setattr(client, "CALL_SECONDS", 0.1)

    async def check():
        with pytest.raises(client.PostHogMCPError) as error:
            async with client.connect_posthog() as connection:
                await connection.november_completion_counts()
        assert error.value.code == code
        assert KEY not in str(error.value)
        assert error.value.__cause__ is None and error.value.__context__ is None

    asyncio.run(check())
    assert hosted._closed or scenario in {"initialize_error", "connection_error"}


def test_transport_rejects_another_endpoint(hosted):
    async def check():
        bounded = transport.BoundedMCPTransport(client.ENDPOINT)
        try:
            with pytest.raises(httpx.RequestError):
                await bounded.handle_async_request(httpx.Request("POST", "https://example.com/mcp"))
        finally:
            await bounded.aclose()
    asyncio.run(check())
    assert not hosted.requests


def test_caller_cancellation_propagates(hosted):
    hosted.delay = True

    async def query():
        async with client.connect_posthog() as connection:
            await connection.november_completion_counts()

    async def check():
        task = asyncio.create_task(query())
        await asyncio.wait_for(hosted.query_started.wait(), timeout=2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(check())
