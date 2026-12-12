"""Compute bounded, like-for-like comparisons from Pulse daily count queries."""

from datetime import date, timedelta
import re

from pulse_posthog.client import DATASET, ENDPOINT, SQL_TOOL


MAX_COMPARISONS = 12
MAX_COUNT = 2**63 - 1
HEADER = ["utc_day", "event", "event_count"]


def _rows(data):
    if (isinstance(data, dict) and data.keys() <= {"results", "columns", "truncated"}
            and isinstance(data.get("results"), list)):
        if data.get("columns", HEADER) == HEADER and data.get("truncated", False) is False:
            return data["results"]
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], str):
        lines = data[0].splitlines()
        if lines and lines[0].split("|") == HEADER:
            return [line.split("|") for line in lines[1:]]
    return None


def compare_daily_counts(entry):
    """Compare adjacent UTC days for each requested event within one query."""
    args = entry["arguments"]
    if args.get("daily") is not True:
        return None
    result = entry["result"]
    if entry["truncated"] or result.get("truncated") is not False:
        return {"status": "incomplete_result"}
    query = result.get("query") or {}
    source = result.get("source") or {}
    if (source.get("endpoint") != ENDPOINT or source.get("tool") != SQL_TOOL
            or type(source.get("project_id")) is not int
            or query.get("start_utc") != args["start"]
            or query.get("end_exclusive_utc") != args["end"]
            or "synthetic_dataset" not in query
            or query["synthetic_dataset"] != (DATASET if args["synthetic_only"] else None)):
        return {"status": "unverified_query_scope"}
    rows = _rows(result.get("data"))
    if rows is None or len(rows) > 630:
        return {"status": "unsupported_result"}
    start, end = date.fromisoformat(args["start"]), date.fromisoformat(args["end"])
    days = [(start + timedelta(days=index)).isoformat() for index in range((end - start).days)]
    if len(days) < 2:
        return {"status": "no_adjacent_days"}
    events = list(dict.fromkeys(args["events"]))
    counts = {}
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) != 3:
            return {"status": "invalid_rows"}
        day, event, count = row
        if isinstance(count, str) and re.fullmatch(r"[0-9]{1,19}", count):
            count = int(count)
        if day not in days or event not in events or type(count) is not int or not 0 <= count <= MAX_COUNT:
            return {"status": "invalid_rows"}
        if (day, event) in counts:
            return {"status": "duplicate_rows"}
        counts[day, event] = count
    comparisons = []
    for before, after in zip(days, days[1:]):
        for event in events:
            if len(comparisons) == MAX_COMPARISONS:
                return {"status": "ok", "truncated": True, "comparisons": comparisons}
            old, new = counts.get((before, event), 0), counts.get((after, event), 0)
            comparisons.append({"event": event, "before_utc": before, "after_utc": after,
                                "before_count": old, "after_count": new, "change": new - old})
    return {"status": "ok", "truncated": False, "comparisons": comparisons}
