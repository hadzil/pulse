"""Run one allowlisted synchronous GitHub wrapper call off the event loop."""

import json
import sys

from pulse_github.tools import GitHubTools
from pulse_support.tools import GITHUB_NAMES, MAX_ARGUMENT_BYTES, ToolError, validate_arguments
from pulse_support.evidence import json_text


def main():
    try:
        request = json.loads(sys.stdin.buffer.read(MAX_ARGUMENT_BYTES + 256))
        name = request["name"]
        if name not in GITHUB_NAMES:
            return 1
        validated = validate_arguments(name, json_text(request["arguments"]))
        result = getattr(GitHubTools(), GITHUB_NAMES[name])(**validated)
        print(json_text(result))
    except (KeyError, TypeError, ValueError, ToolError):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
