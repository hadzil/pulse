"""Inspect or record one human decision against an immutable correction."""

import argparse
import json
import unicodedata
from uuid import UUID

import psycopg

from pulse_handoff import storage


def terminal_text(text):
    return "".join(
        ascii(char)[1:-1] if unicodedata.category(char).startswith("C") and char not in "\n\t" else char
        for char in text
    )


def run(args, settings, confirm=input):
    try:
        draft = storage.correction(settings, args.correction_id)
        if draft is None:
            print("Correction not found.")
            return 1
        print(f"Correction {draft['correction_id']} ({draft['status']})")
        print(terminal_text(draft["content"]))
        if not draft["citations"]:
            print("Supporting citations are unavailable. A decision cannot be recorded here.")
            return 1
        print(json.dumps(draft["citations"], ensure_ascii=True, indent=2))
        if draft["operator_id"]:
            print(f"Decided by {terminal_text(draft['operator_id'])} at {draft['decided_at'].isoformat()}")
        if args.action == "inspect":
            return 0
        if draft["status"] != "pending":
            print("A decision already exists for this correction.")
            return 1
        phrase = f"{args.action} {args.correction_id}"
        if confirm(f"Type {phrase} to record this decision: ").removesuffix("\r") != phrase:
            print("No decision recorded.")
            return 1
        decision = {"approve": "approved", "reject": "rejected"}[args.action]
        storage.decide(settings, args.correction_id, decision)
    except psycopg.errors.UniqueViolation:
        print("A decision already exists for this correction.")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("No decision recorded.")
        return 1
    except psycopg.Error:
        print("The correction operation could not be completed.")
        return 1
    print(f"Decision recorded for {args.correction_id}.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect", "approve", "reject"))
    parser.add_argument("correction_id", type=UUID)
    args = parser.parse_args()
    try:
        settings = storage.from_env("operator")
    except (ValueError, KeyError):
        print("Operator configuration is missing or invalid.")
        return 1
    return run(args, settings)


if __name__ == "__main__":
    raise SystemExit(main())
