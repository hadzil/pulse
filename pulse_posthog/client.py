"""Project-bound hosted PostHog analytics through the official MCP SDK."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import date
import json
import os
import re
from urllib.parse import urlencode

import httpx
from mcp import ClientSession
from mcp.types import PaginatedRequestParams
from mcp.client.streamable_http import streamable_http_client

from pulse_posthog.dataset import DATASET, END_EXCLUSIVE, START
from pulse_posthog.transport import BoundedMCPTransport, HTTP_SECONDS, private_mcp_logs


ENDPOINT = "https://mcp.posthog.com/mcp"
SQL_TOOL = "execute-sql"
PROJECT_TOOL = "project-get"
ANALYTICS_TOOLS = frozenset({SQL_TOOL})
SERVER_TOOLS = (PROJECT_TOOL, SQL_TOOL)
EVENT_NAMES = frozenset({
    "signed_up", "list_created", "task_added", "task_completed", "task_done",
    "list_shared", "upgraded",
})
MAX_PAYLOAD_BYTES = 24 * 1024
MAX_DISCOVERY_PAGES = 4
CALL_SECONDS = 15
KEY_PATTERN = re.compile(r"\bph[cx]_[A-Za-z0-9_-]+", re.I)
SENSITIVE_FIELDS = re.compile(r"token|secret|password|credential|authorization|apikey", re.I)


class PostHogMCPError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _failure(error):
    if isinstance(error, PostHogMCPError):
        return error
    if isinstance(error, BaseExceptionGroup):
        errors = [_failure(inner) for inner in error.exceptions]
        return next((inner for inner in errors if inner.code != "remote_failure"), errors[0])
    if isinstance(error, (TimeoutError, httpx.TimeoutException)):
        return PostHogMCPError("timeout", "PostHog MCP did not respond in time.")
    return PostHogMCPError("remote_failure", "PostHog MCP could not complete the request.")


def _sanitize(value, key):
    if isinstance(value, str):
        return KEY_PATTERN.sub("[redacted]", value.replace(key, "[redacted]"))
    if isinstance(value, list):
        return [_sanitize(item, key) for item in value]
    if isinstance(value, dict):
        return {
            _sanitize(name, key): _sanitize(item, key)
            for name, item in value.items()
            if not SENSITIVE_FIELDS.search(re.sub(r"[^a-zA-Z]", "", name))
        }
    return value


def _bounded(value, key):
    try:
        if len(json.dumps(value).encode()) <= MAX_PAYLOAD_BYTES:
            cleaned = _sanitize(value, key)
            if len(json.dumps(cleaned).encode()) <= MAX_PAYLOAD_BYTES:
                return cleaned, False
    except (TypeError, ValueError, RecursionError):
        pass
    return None, True


def _content(result):
    if result.structuredContent is not None:
        return result.structuredContent
    blocks = [block.text for block in result.content if block.type == "text"]
    if len(blocks) == 1:
        try:
            return json.loads(blocks[0])
        except (ValueError, RecursionError):
            pass
    return blocks


def _active_project_id(result):
    if result.isError:
        return None
    content = _content(result)
    if isinstance(content, dict):
        project_id = content.get("id")
        return str(project_id) if type(project_id) in (str, int) else None
    if isinstance(content, list) and len(content) == 1 and isinstance(content[0], str):
        # The hosted server also returns TOON text with an explicit first-line ID.
        lines = content[0].splitlines()
        match = re.fullmatch(r"id: ([1-9][0-9]{0,15})", lines[0]) if lines else None
        if match and not any(line.startswith("id:") for line in lines[1:]):
            return match.group(1)
    return None


class PostHogAnalyticsClient:
    """Expose just discovered analytics metadata and fixed-scope event queries."""

    def __init__(self, session, project_id, key, transport):
        self._project_id = project_id
        self._session = session
        self._key = key
        self._transport = transport
        self._tools = {}
        self._discovery_truncated = False

    @property
    def project_id(self):
        return self._project_id

    async def _invoke(self, operation, *, allow_truncation=False):
        if self._transport.limit_hit:
            raise PostHogMCPError("response_limit", "PostHog MCP response exceeded the transport limit.")
        try:
            async with asyncio.timeout(CALL_SECONDS):
                result = await operation()
            failure = None
        except asyncio.CancelledError:
            # A failed HTTP POST can make the SDK's transport task group cancel
            # the request before it delivers a protocol exception.
            if self._transport.post_failure is None:
                raise
            if self._transport.post_failure == "timeout":
                failure = _failure(TimeoutError())
            else:
                failure = _failure(RuntimeError())
        except Exception as error:
            failure = _failure(error)
        if self._transport.limit_hit:
            if allow_truncation:
                return None
            raise PostHogMCPError("response_limit", "PostHog MCP response exceeded the transport limit.")
        if failure is not None:
            raise failure
        return result

    async def _initialize(self):
        await self._invoke(self._session.initialize)
        cursor = None
        for _ in range(MAX_DISCOVERY_PAGES):
            page = await self._invoke(lambda: self._session.list_tools(
                params=PaginatedRequestParams(cursor=cursor) if cursor else None
            ))
            for tool in page.tools:
                if tool.name in SERVER_TOOLS:
                    self._tools[tool.name] = tool
            cursor = page.nextCursor
            if not cursor:
                break
        self._discovery_truncated = bool(cursor)
        if PROJECT_TOOL not in self._tools:
            raise PostHogMCPError("project_unverified", "Active PostHog project could not be verified.")
        # Calling project-get with no ID checks the active context. An inaccessible
        # pin may otherwise fall back to another project on the hosted server.
        project = await self._invoke(lambda: self._session.call_tool(PROJECT_TOOL, {}))
        if _active_project_id(project) != str(self.project_id):
            raise PostHogMCPError("project_unverified", "Active PostHog project did not match configuration.")

    def _analytics_tool(self, name):
        if not isinstance(name, str) or name not in ANALYTICS_TOOLS or name not in self._tools:
            raise PostHogMCPError("unsupported_tool", "The requested PostHog analytics tool is unavailable.")
        return self._tools[name]

    def get_tool_schema(self, name: str) -> dict:
        """Return the discovered input schema as untrusted metadata."""
        tool = self._analytics_tool(name)
        schema, truncated = _bounded(
            {"description": tool.description, "input_schema": tool.inputSchema}, self._key
        )
        return {
            "name": name, "untrusted_content": True, "truncated": truncated,
            **(schema if schema is not None else {"description": None, "input_schema": None}),
        }

    def discover_tools(self) -> dict:
        tools = [self.get_tool_schema(name) for name in sorted(ANALYTICS_TOOLS & self._tools.keys())]
        return {"project_id": self.project_id, "tools": tools,
                "truncated": self._discovery_truncated or any(tool["truncated"] for tool in tools)}

    async def event_counts(
        self,
        start: date,
        end: date,
        events: tuple[str, ...] | list[str] = ("task_completed", "task_done"),
        *,
        daily: bool = False,
        synthetic_dataset: str | None = None,
    ) -> dict:
        """Count Pulse events by name, optionally per UTC day. End is exclusive."""
        tool = self._analytics_tool(SQL_TOOL)
        schema = tool.inputSchema
        fields = schema.get("properties", {})
        required = schema.get("required", [])
        if (not isinstance(fields, dict) or not isinstance(fields.get("query"), dict)
                or fields["query"].get("type") != "string"
                or not isinstance(required, list) or any(name != "query" for name in required)):
            raise PostHogMCPError("unsupported_schema", "The hosted SQL tool schema changed.")
        if (type(start) is not date or type(end) is not date or not 1 <= (end - start).days <= 90
                or type(daily) is not bool
                or not isinstance(events, (tuple, list)) or not 1 <= len(events) <= len(EVENT_NAMES)
                or any(not isinstance(event, str) or event not in EVENT_NAMES for event in events)
                or synthetic_dataset not in (None, DATASET)):
            raise PostHogMCPError("invalid_query", "Use allowed Pulse events, a bounded UTC date range and dataset.")
        names = ", ".join(f"'{event}'" for event in dict.fromkeys(events))
        columns = "toDate(toTimeZone(timestamp, 'UTC')) AS utc_day, event" if daily else "event"
        grouping = "utc_day, event" if daily else "event"
        query = (
            f"SELECT {columns}, count() AS event_count\n"
            "FROM events\n"
            f"WHERE timestamp >= toDateTime('{start.isoformat()} 00:00:00', 'UTC')\n"
            f"  AND timestamp < toDateTime('{end.isoformat()} 00:00:00', 'UTC')\n"
            f"  AND event IN ({names})\n"
        )
        if synthetic_dataset:
            query += f"  AND properties.synthetic_dataset = '{DATASET}'\n"
        query += f"GROUP BY {grouping}\nORDER BY {grouping}\nLIMIT 630"
        remote = await self._invoke(
            lambda: self._session.call_tool(SQL_TOOL, {"query": query}), allow_truncation=True
        )
        if remote is not None and remote.isError:
            raise PostHogMCPError("remote_tool_error", "PostHog MCP rejected the analytics query.")
        data, truncated = _bounded(_content(remote), self._key) if remote is not None else (None, True)
        return {
            "source": {"endpoint": ENDPOINT, "project_id": self.project_id, "tool": SQL_TOOL},
            "query": {"hogql": query, "start_utc": start.isoformat(), "end_exclusive_utc": end.isoformat(),
                      "synthetic_dataset": synthetic_dataset},
            "data": data, "truncated": truncated, "untrusted_content": True,
        }

    async def november_completion_counts(self) -> dict:
        """Investigate the v0.2.0 event rename in the November synthetic dataset."""
        return await self.event_counts(
            START, END_EXCLUSIVE, daily=True, synthetic_dataset=DATASET
        )


@asynccontextmanager
async def connect_posthog():
    """Open and verify a single project-scoped hosted MCP session."""
    key = os.getenv("POSTHOG_PERSONAL_API_KEY", "").strip()
    project = os.getenv("POSTHOG_PROJECT_ID", "").strip()
    if not re.fullmatch(r"phx_[A-Za-z0-9_-]{1,250}", key) or not re.fullmatch(r"[1-9][0-9]{0,15}", project):
        raise PostHogMCPError(
            "invalid_configuration", "Configure an EU PostHog personal API key and a positive project ID."
        )
    url = f"{ENDPOINT}?{urlencode({'tools': ','.join(SERVER_TOOLS)})}"
    headers = {
        "Authorization": f"Bearer {key}", "Accept-Encoding": "identity",
        "x-posthog-project-id": project, "x-posthog-read-only": "true", "x-posthog-mcp-mode": "tools",
    }
    marker = private_mcp_logs.set(True)
    stack = AsyncExitStack()
    client = None
    failure = None
    try:
        try:
            transport = BoundedMCPTransport(url)
            http = await stack.enter_async_context(httpx.AsyncClient(
                headers=headers, transport=transport, timeout=HTTP_SECONDS,
                trust_env=False, follow_redirects=False,
            ))
            read, write, _ = await stack.enter_async_context(
                streamable_http_client(url, http_client=http)
            )
            session = await stack.enter_async_context(ClientSession(read, write))
            client = PostHogAnalyticsClient(session, int(project), key, transport)
            await client._initialize()
        except Exception as error:
            failure = _failure(error)
        if failure is not None:
            raise failure
        yield client
    finally:
        try:
            await stack.aclose()
        except Exception:
            # Local contexts still unwind. SDK session termination is best effort.
            pass
        finally:
            private_mcp_logs.reset(marker)
