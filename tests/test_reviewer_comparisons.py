import pytest

from pulse_posthog.client import DATASET, ENDPOINT, SQL_TOOL
from pulse_reviewer.comparisons import compare_daily_counts
from pulse_reviewer.review import Review
from pulse_support.evidence import EvidenceRegistry, Redactor


ARGS = {"start": "2026-01-02", "end": "2026-01-04", "daily": True,
        "events": ["task_added", "list_created"], "synthetic_only": True}
ROWS = [["2026-01-02", "task_added", 9], ["2026-01-03", "list_created", 6]]


def evidence(data, **updates):
    result = {
        "source": {"endpoint": ENDPOINT, "project_id": 42, "tool": SQL_TOOL},
        "query": {"start_utc": ARGS["start"], "end_exclusive_utc": ARGS["end"], "synthetic_dataset": DATASET},
        "truncated": False, "data": data,
    }
    return {"tool": "posthog_event_counts", "arguments": ARGS.copy(), "result": result,
            "truncated": False, "evidence_id": "fresh:E1", **updates}


@pytest.mark.parametrize("data", [
    {"results": ROWS},
    ["utc_day|event|event_count\n2026-01-02|task_added|9\n2026-01-03|list_created|6"],
])
def test_same_event_deltas_projected_on_the_same_evidence(data):
    entry = evidence(data)
    review = Review({"answer": "", "citations": {}, "attempts": [], "attempts_omitted": False}, Redactor())
    view = review.model_data(EvidenceRegistry(Redactor()), entry)
    assert view["evidence_id"] == "fresh:E1"
    assert view["daily_comparisons"] == entry["daily_comparisons"] == {
        "status": "ok", "truncated": False, "comparisons": [
            {"event": "task_added", "before_utc": "2026-01-02", "after_utc": "2026-01-03",
             "before_count": 9, "after_count": 0, "change": -9},
            {"event": "list_created", "before_utc": "2026-01-02", "after_utc": "2026-01-03",
             "before_count": 0, "after_count": 6, "change": 6},
        ],
    }


@pytest.mark.parametrize(("data", "status"), [
    ({"results": ROWS + ROWS}, "duplicate_rows"),
    ({"results": ROWS, "truncated": True}, "unsupported_result"),
    ({"results": ROWS, "has_more": True}, "unsupported_result"),
    (["event|event_count\ntask_added|9"], "unsupported_result"),
    ({"results": [["2026-01-04", "task_added", 5]]}, "invalid_rows"),
    ({"results": [["2026-01-02", "task_done", 5]]}, "invalid_rows"),
])
def test_ambiguous_or_incomplete_rows_are_not_compared(data, status):
    assert compare_daily_counts(evidence(data)) == {"status": status}


def test_truncated_result_never_imputes_zero():
    assert compare_daily_counts(evidence({"results": ROWS}, truncated=True)) == {
        "status": "incomplete_result",
    }


def test_comparison_output_is_bounded():
    entry = evidence({"results": ROWS})
    entry["arguments"]["end"] = "2026-01-20"
    entry["result"]["query"]["end_exclusive_utc"] = "2026-01-20"
    result = compare_daily_counts(entry)
    assert result["truncated"] and len(result["comparisons"]) == 12
