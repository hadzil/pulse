"""Discover the hosted MCP tools or request the Pulse November breakdown."""

import argparse
import asyncio
import json

from pulse_posthog.client import PostHogMCPError, connect_posthog


async def run(november):
    try:
        async with connect_posthog() as client:
            result = await client.november_completion_counts() if november else client.discover_tools()
    except PostHogMCPError as error:
        print(json.dumps({"error": error.code, "message": str(error)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--november", action="store_true", help="Query November synthetic completions.")
    raise SystemExit(asyncio.run(run(parser.parse_args().november)))
