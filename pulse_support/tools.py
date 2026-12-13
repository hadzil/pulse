"""Local tool definitions and adapters for the three existing integrations."""

import asyncio
from datetime import date
import json
import os
import re
import signal
import sys

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from pulse_posthog.client import DATASET, EVENT_NAMES, connect_posthog
from pulse_posthog.dataset import START, END_EXCLUSIVE
from pulse_support.evidence import json_text


DATABASE_NAMES = {"get_user_account", "get_user_sharing_status", "get_user_task_summary"}
GITHUB_NAMES = {
    "github_list_releases": "list_releases",
    "github_list_pull_requests": "list_pull_requests",
    "github_get_pull_request": "get_pull_request",
    "github_list_issues": "list_issues",
    "github_get_repository_file": "get_repository_file",
}
GITHUB_ENV = ("PATH", "SystemRoot", "WINDIR", "PULSE_GITHUB_REPO", "PULSE_GITHUB_TOKEN")
MCP_ENV = ("MCP_DB_HOST", "MCP_DB_PORT", "MCP_DB_NAME", "MCP_DB_USER", "MCP_DB_PASSWORD")
WORKER_BYTES = 192 * 1024
MAX_ARGUMENT_BYTES = 4_096


def _function(name, description, properties):
    return {
        "type": "function", "name": name, "description": description, "strict": True,
        "parameters": {
            "type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False,
        },
    }


EMAIL = {"email": {"type": "string"}}
LIMIT = {"limit": {"type": "integer"}}
TOOLS = [
    _function("get_user_account", "Check whether a Pulse account exists and read its plan.", EMAIL),
    _function("get_user_sharing_status", "Read an account's sharing limit and distinct owned lists shared.", EMAIL),
    _function("get_user_task_summary", "Read aggregate counts of an account's owned lists and tasks.", EMAIL),
    _function("github_list_releases", "List recent Pulse releases, descriptions, and tags. Limit 1–20.", LIMIT),
    _function("github_list_pull_requests", "List recent Pulse pull requests, including merges. Limit 1–20.", LIMIT),
    _function("github_get_pull_request", "Read a numbered Pulse pull request, changed files, and bounded diff.",
              {"number": {"type": "integer"}}),
    _function("github_list_issues", "List recent Pulse issues, including closed issues. Limit 1–20.", LIMIT),
    _function("github_get_repository_file", "Read a repository-relative UTF-8 file at a branch, tag, or commit.",
              {"path": {"type": "string"}, "ref": {"type": "string"}}),
    _function("posthog_event_counts",
              "Count known Pulse events in a UTC date range with an exclusive end. "
              "Set daily for a breakdown. With synthetic_only=true the dataset spans "
              f"[{START}, {END_EXCLUSIVE}) UTC. These bounds do not guarantee complete telemetry. "
              "With synthetic_only=false coverage is unknown.",
              {"start": {"type": "string"}, "end": {"type": "string"},
               "events": {"type": "array", "items": {"type": "string", "enum": sorted(EVENT_NAMES)}},
               "daily": {"type": "boolean"}, "synthetic_only": {"type": "boolean"}}),
]
VALIDATORS = {tool["name"]: Draft202012Validator(tool["parameters"]) for tool in TOOLS}


class ToolError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def restricted_env(names):
    return {name: os.environ[name] for name in names if name in os.environ}


def validate_arguments(name, encoded):
    if name not in VALIDATORS:
        raise ToolError("unsupported_tool")
    if not isinstance(encoded, str) or len(encoded) > MAX_ARGUMENT_BYTES:
        raise ToolError("invalid_arguments")
    try:
        args = json.loads(encoded)
        valid = len(encoded.encode("utf-8")) <= MAX_ARGUMENT_BYTES and VALIDATORS[name].is_valid(args)
    except (ValueError, RecursionError):
        valid = False
    if not valid:
        raise ToolError("invalid_arguments")
    if name in DATABASE_NAMES:
        email = args["email"].strip().lower()
        if len(email) > 254 or not re.fullmatch(
            r"[^\s@\x00-\x1f\x7f]+@[^\s@\x00-\x1f\x7f]+\.[^\s@\x00-\x1f\x7f]+", email
        ):
            raise ToolError("invalid_arguments")
        args["email"] = email
    if "limit" in args and (type(args["limit"]) is not int or not 1 <= args["limit"] <= 20):
        raise ToolError("invalid_arguments")
    if "number" in args and (type(args["number"]) is not int or not 1 <= args["number"] <= 2_147_483_647):
        raise ToolError("invalid_arguments")
    if name == "github_get_repository_file":
        path, ref = args["path"], args["ref"]
        if (not 1 <= len(path) <= 512 or re.search(r"[\\:%\x00-\x1f\x7f\ud800-\udfff]", path)
                or any(part in {"", ".", ".."} for part in path.split("/"))
                or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,199}", ref)
                or ".." in ref or any(part in {"", "."} for part in ref.split("/"))):
            raise ToolError("invalid_arguments")
    if name == "posthog_event_counts":
        try:
            start, end = (date.fromisoformat(args[field]) for field in ("start", "end"))
        except ValueError:
            raise ToolError("invalid_arguments") from None
        if (not 1 <= (end - start).days <= 90
                or not 1 <= len(args["events"]) <= len(EVENT_NAMES)
                or start.isoformat() != args["start"] or end.isoformat() != args["end"]):
            raise ToolError("invalid_arguments")
    return args


async def _database(name, args):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "pulse_mcp.server"], env=restricted_env(MCP_ENV),
    )
    with open(os.devnull, "w", encoding="utf-8") as stderr:
        async with stdio_client(params, errlog=stderr) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name, args)
                if result.isError or result.structuredContent is None:
                    raise ToolError("database_tool_failed")
                return result.structuredContent


async def _github(name, args):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "pulse_support.github_worker",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, env=restricted_env(GITHUB_ENV),
        start_new_session=os.name == "posix",
    )
    try:
        process.stdin.write(json_text({"name": name, "arguments": args}).encode())
        await process.stdin.drain()
        process.stdin.close()
        output = bytearray()
        while chunk := await process.stdout.read(min(8192, WORKER_BYTES + 1 - len(output))):
            output.extend(chunk)
            if len(output) > WORKER_BYTES:
                raise ToolError("github_output_limit")
        if await process.wait() != 0:
            raise ToolError("github_tool_failed")
        return json.loads(output)
    finally:
        if process.returncode is None:
            try:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


async def execute_tool(name, args):
    if name in DATABASE_NAMES:
        return await _database(name, args)
    if name in GITHUB_NAMES:
        return await _github(name, args)
    if name == "posthog_event_counts":
        async with connect_posthog() as client:
            return await client.event_counts(
                date.fromisoformat(args["start"]), date.fromisoformat(args["end"]), args["events"],
                daily=args["daily"], synthetic_dataset=DATASET if args["synthetic_only"] else None,
            )
    raise ToolError("unsupported_tool")
