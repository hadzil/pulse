"""Use the official MCP client to call all Pulse tools over a stdio command."""

import argparse
import asyncio
import json
import os

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(command, email):
    config = ("MCP_DB_HOST", "MCP_DB_PORT", "MCP_DB_NAME", "MCP_DB_USER", "MCP_DB_PASSWORD")
    env = {name: os.environ[name] for name in config if name in os.environ}
    params = StdioServerParameters(command=command[0], args=command[1:], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            results = {}
            for tool in tools.tools:
                result = await session.call_tool(tool.name, {"email": email})
                if result.isError or result.structuredContent is None:
                    print("Pulse MCP tool call failed.")
                    return 1
                results[tool.name] = result.structuredContent
    print(json.dumps(results, indent=2))
    return 0 if results and all(result.get("exists") for result in results.values()) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error("Provide the stdio server command after the email.")
    raise SystemExit(asyncio.run(check(args.command, args.email)))
