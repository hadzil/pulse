"""Bound and pin the HTTP transport used by the official MCP SDK."""

import asyncio
from contextvars import ContextVar
import logging

import httpx


HTTP_SECONDS = 12
WIRE_BYTES = 256 * 1024
private_mcp_logs = ContextVar("pulse_private_posthog_logs", default=False)


class _SuppressPrivateLogs(logging.Filter):
    def filter(self, record):
        return not private_mcp_logs.get()


# The SDK can log entire messages or parse failures. Only suppress these loggers
# inside this client context, including its SDK background tasks.
for _name in (
    "client", "mcp.client.streamable_http", "mcp.client.session", "mcp.shared.session",
    "httpx", "httpcore.connection", "httpcore.http11", "httpcore.http2",
    "httpcore.connection_pool",
):
    logging.getLogger(_name).addFilter(_SuppressPrivateLogs())


class _BoundedStream(httpx.AsyncByteStream):
    def __init__(self, stream, deadline, transport):
        self.stream = stream
        self.deadline = deadline
        self.transport = transport

    async def __aiter__(self):
        received = 0
        iterator = self.stream.__aiter__()
        while True:
            async with asyncio.timeout_at(self.deadline):
                chunk = await anext(iterator, None)
            if chunk is None:
                return
            received += len(chunk)
            if received > WIRE_BYTES:
                self.transport.limit_hit = True
                raise httpx.ReadError("MCP response exceeded the transport limit.")
            yield chunk

    async def aclose(self):
        await self.stream.aclose()


class BoundedMCPTransport(httpx.AsyncBaseTransport):
    def __init__(self, url):
        self.url = httpx.URL(url)
        self.transport = httpx.AsyncHTTPTransport(trust_env=False)
        self.limit_hit = False
        self.post_failure = None

    async def handle_async_request(self, request):
        if request.url != self.url or request.method not in {"GET", "POST", "DELETE"}:
            raise httpx.RequestError("Unexpected MCP transport destination or method.")
        deadline = asyncio.get_running_loop().time() + HTTP_SECONDS
        try:
            async with asyncio.timeout_at(deadline):
                response = await self.transport.handle_async_request(request)
        except (TimeoutError, httpx.TimeoutException):
            if request.method == "POST":
                self.post_failure = "timeout"
            raise
        except httpx.HTTPError:
            if request.method == "POST":
                self.post_failure = "remote_failure"
            raise
        if request.method == "POST" and not response.is_success:
            self.post_failure = "remote_failure"
        # Identity encoding means the byte budget also bounds JSON/SSE decoding.
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            if request.method == "POST":
                self.post_failure = "remote_failure"
            await response.aclose()
            raise httpx.ReadError("Compressed MCP responses are unsupported.")
        response.stream = _BoundedStream(response.stream, deadline, self)
        return response

    async def aclose(self):
        await self.transport.aclose()
