"""Compute bounded, like-for-like comparisons from Pulse daily count queries."""

from datetime import date, timedelta

from pulse_posthog.client import ENDPOINT, SQL_TOOL
from pulse_posthog.dataset import DATASET, coverage, parse_counts


MAX_COMPARISONS = 12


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
    overlap = coverage(args)
    if overlap in {"outside", "partial"}:
        return {"status": f"{overlap}_coverage"}
    counts, error = parse_counts(args, result.get("data"))
    if error or not counts:
        return {"status": error or "no_observations"}
    start, end = date.fromisoformat(args["start"]), date.fromisoformat(args["end"])
    days = [(start + timedelta(days=index)).isoformat() for index in range((end - start).days)]
    if len(days) < 2:
        return {"status": "no_adjacent_days"}
    events = list(dict.fromkeys(args["events"]))
    observed_days = {day for day, event in counts}
    comparisons = []
    for before, after in zip(days, days[1:]):
        # Missing groups can count as zero records only on observed days.
        if before not in observed_days or after not in observed_days:
            continue
        for event in events:
            if (before, event) not in counts and (after, event) not in counts:
                continue
            if len(comparisons) == MAX_COMPARISONS:
                return {"status": "ok", "truncated": True, "comparisons": comparisons}
            old, new = counts.get((before, event), 0), counts.get((after, event), 0)
            comparisons.append({"event": event, "before_utc": before, "after_utc": after,
                                "before_count": old, "after_count": new, "change": new - old})
    if not comparisons:
        return {"status": "no_adjacent_observations"}
    return {"status": "ok", "truncated": False, "comparisons": comparisons}
