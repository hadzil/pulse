"""Stateless OpenAI Responses adapter, with no private reasoning in the trace."""

from dataclasses import dataclass
import logging
import os
import re
import socket
import ssl

from openai import APIError, APIStatusError, AsyncOpenAI, DefaultAsyncHttpxClient

from pulse_posthog.transport import private_mcp_logs


logger = logging.getLogger(__name__)
SAFE_ERROR_CLASSES = frozenset({
    "APIConnectionError", "APITimeoutError", "APIError", "APIStatusError",
    "AuthenticationError", "BadRequestError", "ConflictError", "InternalServerError",
    "NotFoundError", "PermissionDeniedError", "RateLimitError", "UnprocessableEntityError",
})
SAFE_API_CODES = frozenset({
    "account_deactivated", "api_key_spend_limit_exceeded", "billing_hard_limit_reached",
    "context_length_exceeded",
    "insufficient_quota", "invalid_api_key", "invalid_json_schema", "invalid_request_error",
    "invalid_value", "missing_required_parameter", "model_not_found", "permission_denied",
    "organization_spend_limit_exceeded", "organization_usage_limit_exceeded",
    "project_not_found", "project_spend_limit_exceeded", "rate_limit_exceeded",
    "server_is_overloaded", "slow_down", "unsupported_parameter", "unsupported_value",
    "usage_limit_exceeded",
})
SAFE_API_TYPES = frozenset({
    "insufficient_quota", "invalid_request_error", "rate_limit_error", "service_unavailable_error",
})
SAFE_PARAMETERS = frozenset({
    "input", "instructions", "max_output_tokens", "model", "store",
    "text.format", "text.format.schema", "tools", "tool_choice", "truncation",
})


class _SuppressProviderLogs(logging.Filter):
    def filter(self, record):
        return not private_mcp_logs.get()


for _logger in (
    "openai", "openai._base_client", "openai._client", "httpx2",
    "httpcore2.connection", "httpcore2.connection_pool", "httpcore2.http11", "httpcore2.http2",
):
    logging.getLogger(_logger).addFilter(_SuppressProviderLogs())


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ModelRound:
    calls: tuple[ToolCall, ...] = ()
    text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    incomplete: bool = False


class ProviderError(Exception):
    def __init__(self, message, diagnostic=None):
        super().__init__(message)
        self.diagnostic = diagnostic or {}


def safe_provider_diagnostic(error):
    """Project an SDK exception onto a fixed allowlist of safe diagnostics."""
    name = type(error).__name__
    diagnostic = {
        "exception": name if isinstance(error, APIError) and name in SAFE_ERROR_CLASSES
        else "Exception",
    }
    if isinstance(error, APIStatusError) and type(error.status_code) is int:
        if 100 <= error.status_code <= 599:
            diagnostic["http_status"] = error.status_code
    if isinstance(error, APIError):
        body = error.body if isinstance(error.body, dict) else {}
        if isinstance(body.get("error"), dict):
            body = body["error"]
        for field, allowed in (("code", SAFE_API_CODES), ("type", SAFE_API_TYPES),
                               ("param", SAFE_PARAMETERS)):
            value = getattr(error, field, None)
            if not isinstance(value, str) or value not in allowed:
                value = body.get(field)
            if isinstance(value, str) and value in allowed:
                diagnostic[field] = value
    cause = error.__cause__
    for _ in range(8):
        if isinstance(cause, ssl.SSLCertVerificationError):
            diagnostic["transport_cause"] = "tls_certificate_verification"
            break
        if isinstance(cause, socket.gaierror):
            diagnostic["transport_cause"] = "dns_resolution"
            break
        if cause is None:
            break
        cause = cause.__cause__
    return diagnostic


FINAL_SCHEMA = {
    "type": "json_schema",
    "name": "pulse_support_answer",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["claims", "needs_more_evidence"],
        "properties": {
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["text", "evidence_ids"],
                    "properties": {
                        "text": {"type": "string"},
                        "evidence_ids": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "needs_more_evidence": {"type": "boolean"},
        },
    },
}


class OpenAIProvider:
    def __init__(self, client, model):
        self.client = client
        self.model = model

    @classmethod
    def from_env(cls, *, key_env="OPENAI_API_KEY", model_env="OPENAI_MODEL"):
        key = os.getenv(key_env, "").strip()
        model = os.getenv(model_env, "gpt-4.1-mini").strip()
        if not key or not re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", model):
            raise ProviderError("OpenAI provider configuration is missing or invalid.")
        return cls(AsyncOpenAI(
            api_key=key,
            base_url="https://api.openai.com/v1",
            http_client=DefaultAsyncHttpxClient(trust_env=False, follow_redirects=False),
            max_retries=0,
        ), model)

    async def close(self):
        await self.client.close()

    async def respond(self, instructions, messages, tools, max_output_tokens, *, schema=FINAL_SCHEMA,
                      require_tool=False):
        marker = private_mcp_logs.set(True)
        diagnostic = None
        try:
            response = await self.client.responses.create(
                model=self.model, instructions=instructions, input=messages,
                tools=tools, tool_choice=("required" if require_tool else "auto") if tools else "none",
                store=False, truncation="disabled", max_output_tokens=max_output_tokens,
                text={"format": schema},
            )
        except Exception as error:
            diagnostic = safe_provider_diagnostic(error)
        finally:
            private_mcp_logs.reset(marker)
        if diagnostic is not None:
            logger.warning("OpenAI request failed: %s", diagnostic)
            raise ProviderError("The OpenAI request failed.", diagnostic)
        usage = response.usage
        if response.status != "completed":
            return ModelRound(incomplete=True,
                              input_tokens=usage.input_tokens if usage else 0,
                              output_tokens=usage.output_tokens if usage else 0)
        calls = tuple(ToolCall(item.call_id, item.name, item.arguments)
                      for item in response.output if item.type == "function_call")
        if calls and any(item.type == "reasoning" for item in response.output):
            raise ProviderError("This model requires reasoning replay for tool continuations.")
        return ModelRound(calls, response.output_text or "",
                          usage.input_tokens if usage else 0, usage.output_tokens if usage else 0)
