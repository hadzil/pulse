"""UTC bounds of the generated dataset and parsing for Pulse count queries."""

from datetime import date
import re


DATASET = "pulse-synthetic-2026-11-v1"
START = date(2026, 11, 5)
END_EXCLUSIVE = date(2026, 12, 1)


def coverage(args):
    """Calendar overlap only. Even full overlap does not guarantee telemetry."""
    if not args["synthetic_only"]:
        return "unknown"
    start, end = date.fromisoformat(args["start"]), date.fromisoformat(args["end"])
    if end <= START or start >= END_EXCLUSIVE:
        return "outside"
    return "full" if START <= start and end <= END_EXCLUSIVE else "partial"


def parse_counts(args, data):
    """Return grouped counts keyed by (UTC day or None, event) and a failure code."""
    header = ["event", "event_count"]
    if args["daily"]:
        header.insert(0, "utc_day")
    rows = None
    if isinstance(data, dict) and data.keys() <= {"results", "rows", "columns", "truncated"}:
        if (data.get("columns", header) == header and data.get("truncated", False) is False
                and ("results" in data) != ("rows" in data)):
            rows = data.get("results", data.get("rows"))
    elif isinstance(data, list) and len(data) == 1 and isinstance(data[0], str):
        lines = data[0].splitlines()
        if lines and lines[0].split("|") == header:
            rows = [line.split("|") for line in lines[1:]]
    if not isinstance(rows, list) or len(rows) > 630:
        return {}, "unsupported_result"
    counts = {}
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) != len(header):
            return {}, "invalid_rows"
        day = row[0] if args["daily"] else None
        if args["daily"]:
            try:
                if not (args["start"] <= day < args["end"] and date.fromisoformat(day).isoformat() == day):
                    return {}, "invalid_rows"
            except (TypeError, ValueError):
                return {}, "invalid_rows"
        event, count = row[-2:]
        if isinstance(count, str) and re.fullmatch(r"[0-9]{1,19}", count):
            count = int(count)
        if event not in args["events"] or type(count) is not int or not 0 <= count < 2**63:
            return {}, "invalid_rows"
        if (day, event) in counts:
            return {}, "duplicate_rows"
        counts[day, event] = count
    return counts, None


def measurement(entry):
    args, result = entry["arguments"], entry["result"]
    data = result.get("data")
    quality = {"coverage": coverage(args), "observations": "unknown"}
    if (entry["truncated"] or entry.get("model_truncated")
            or isinstance(data, dict) and data.get("truncated")):
        quality["observations"] = "incomplete"
    else:
        counts, error = parse_counts(args, data)
        if not error:
            quality.update(observations="observed" if counts else "empty", row_count=len(counts))
    return quality
