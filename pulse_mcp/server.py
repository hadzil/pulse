"""Read-only, local stdio tools for Pulse account support."""

import os
import re
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
import psycopg
from psycopg.rows import dict_row

from pulse_mcp.provision import ROLE


MAX_SHARED_LIST_IDS = 20
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
server = FastMCP("Pulse PostgreSQL")

ACCOUNT_QUERY = """
SELECT user_id, plan FROM pulse_support.accounts WHERE email = %s
"""
SHARING_QUERY = """
SELECT account.user_id, account.plan, shares.distinct_shared_lists, shares.shared_list_ids
FROM pulse_support.accounts AS account
CROSS JOIN LATERAL (
    SELECT coalesce(max(total), 0) AS distinct_shared_lists,
           coalesce(array_agg(list_id ORDER BY list_id), ARRAY[]::integer[]) AS shared_list_ids
    FROM (
        SELECT list_id, count(*) OVER () AS total
        FROM pulse_support.shared_lists
        WHERE user_id = account.user_id
        ORDER BY list_id
        LIMIT %s
    ) AS bounded
) AS shares
WHERE account.email = %s
"""
TASK_QUERY = """
SELECT account.user_id, tasks.owned_lists, tasks.total_tasks,
       tasks.completed_tasks, tasks.outstanding_tasks
FROM pulse_support.accounts AS account
JOIN pulse_support.task_summaries AS tasks USING (user_id)
WHERE account.email = %s
"""


def _lookup(email, query, sources, *parameters) -> dict[str, Any]:
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(
        r"[^\s@\x00-\x1f\x7f]+@[^\s@\x00-\x1f\x7f]+\.[^\s@\x00-\x1f\x7f]+", email
    ):
        return {"error": "invalid_email", "message": "Enter a valid email address."}

    password = os.getenv("MCP_DB_PASSWORD")
    if not password:
        return {"error": "database_unavailable", "message": "Pulse database is unavailable."}
    try:
        with psycopg.connect(
            host=os.getenv("MCP_DB_HOST", "localhost"),
            port=os.getenv("MCP_DB_PORT", "5432"),
            dbname=os.getenv("MCP_DB_NAME", "pulse"),
            user=os.getenv("MCP_DB_USER", ROLE),
            password=password,
            connect_timeout=3,
            options="-c statement_timeout=3000",
            row_factory=dict_row,
        ) as connection:
            connection.read_only = True
            row = connection.execute(query, (*parameters, email)).fetchone()
    except (psycopg.Error, ValueError):
        return {"error": "database_unavailable", "message": "Pulse database is unavailable."}

    if row is None:
        return {"exists": False, "sources": [{"relation": "pulse_support.accounts"}]}
    return {
        "exists": True,
        **row,
        "sources": [{"relation": f"pulse_support.{source}", "user_id": row["user_id"]}
                    for source in sources],
    }


@server.tool(annotations=READ_ONLY)
def get_user_account(email: str) -> dict[str, Any]:
    """Look up a Pulse account by email and return its user ID and plan."""
    return _lookup(email, ACCOUNT_QUERY, ("accounts",))


@server.tool(annotations=READ_ONLY)
def get_user_sharing_status(email: str) -> dict[str, Any]:
    """Report distinct owned lists shared, remaining capacity, and up to 20 list IDs.

    A null limit or remaining capacity means unlimited for a paid account.
    """
    result = _lookup(email, SHARING_QUERY, ("accounts", "shared_lists"), MAX_SHARED_LIST_IDS)
    if result.get("exists"):
        count = result["distinct_shared_lists"]
        limit = 1 if result["plan"] == "free" else None
        result.update(
            sharing_limit=limit,
            remaining_capacity=max(0, limit - count) if limit is not None else None,
            shared_list_ids_limit=MAX_SHARED_LIST_IDS,
            truncated=count > MAX_SHARED_LIST_IDS,
        )
    return result


@server.tool(annotations=READ_ONLY)
def get_user_task_summary(email: str) -> dict[str, Any]:
    """Count owned lists and tasks by completion state, excluding received shares."""
    return _lookup(email, TASK_QUERY, ("accounts", "task_summaries"))


if __name__ == "__main__":
    server.run(transport="stdio")
