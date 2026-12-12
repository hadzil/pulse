"""Install and audit the restricted reviewer role using an owner connection."""

import os
from pathlib import Path

import psycopg
from psycopg import sql

from pulse_mcp.provision import provision as provision_mcp
from pulse_reviewer.storage import ROLE


ORIGINAL = {
    "investigations": "id, question, started_at",
    "answers": "investigation_id, answer, finished_at, qualified, stop_reason, citations",
    "tool_attempts": (
        "investigation_id, ordinal, round_number, tool, arguments, started_at, finished_at, "
        "error, evidence_id, result, sources, truncated, model_truncated"
    ),
}
WRITES = {
    "jobs": "id, investigation_id, trigger",
    "executions": "job_id, attempt",
    "execution_outcomes": "job_id, attempt, error, usage, diagnostics",
    "tool_attempts": "job_id, attempt, ordinal, trace",
    "results": "job_id, verdict, report",
    "corrections": "id, job_id, content, citations",
}
JOB_UPDATES = "status, attempt, claim_token, lease_until, available_at, finished_at"


def provision(connection, password, role=ROLE):
    if not password:
        raise ValueError("A separate reviewer password is required.")
    reader = sql.Identifier(role)
    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(81203025)")
        if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
            connection.execute(sql.SQL("CREATE ROLE {}").format(reader))
        if connection.execute("""
            SELECT 1 FROM pg_roles r WHERE rolname = %s AND (
                EXISTS (SELECT 1 FROM pg_auth_members WHERE member = r.oid)
                OR EXISTS (SELECT 1 FROM pg_shdepend WHERE refclassid = 'pg_authid'::regclass
                           AND refobjid = r.oid AND deptype = 'o'))
            """, (role,)).fetchone():
            raise ValueError("The reviewer role cannot own objects or have role memberships.")
        connection.execute(sql.SQL(
            "ALTER ROLE {} LOGIN NOSUPERUSER NOINHERIT NOCREATEDB NOCREATEROLE "
            "NOREPLICATION NOBYPASSRLS PASSWORD {}"
        ).format(reader, sql.Literal(password)))
        connection.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        dbname = connection.execute("SELECT current_database()").fetchone()[0]
        connection.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(dbname), reader))
        connection.execute(sql.SQL("REVOKE ALL ON SCHEMA pulse_review FROM PUBLIC, {}").format(reader))
        connection.execute(sql.SQL("GRANT USAGE ON SCHEMA pulse_review, pulse_support_trace TO {}").format(reader))
        grants = {}
        for schema, tables in (("pulse_support_trace", ORIGINAL), ("pulse_review", WRITES)):
            for name, columns in tables.items():
                relation = sql.Identifier(schema, name)
                connection.execute(sql.SQL("REVOKE ALL ON {} FROM {}").format(relation, reader))
                if schema == "pulse_review":
                    connection.execute(sql.SQL("REVOKE ALL ON {} FROM PUBLIC").format(relation))
                    grants[(schema, name, "INSERT")] = columns.split(", ")
                else:
                    grants[(schema, name, "SELECT")] = columns.split(", ")
        grants[("pulse_review", "jobs", "SELECT")] = [
            "id", "investigation_id", "trigger", "created_at", "available_at", "status",
            "attempt", "claim_token", "lease_until",
        ]
        grants[("pulse_review", "jobs", "UPDATE")] = JOB_UPDATES.split(", ")
        for (schema, table, privilege), columns in grants.items():
            connection.execute(sql.SQL("GRANT {} ({}) ON {} TO {}").format(
                sql.SQL(privilege), sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.Identifier(schema, table), reader,
            ))
        audit(connection, role, grants)


def audit(connection, role, grants):
    rows = connection.execute("""
        SELECT n.nspname, c.relname, a.attname, p.privilege
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        CROSS JOIN (VALUES ('SELECT'), ('INSERT'), ('UPDATE'), ('REFERENCES')) p(privilege)
        WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
          AND n.nspname NOT LIKE 'pg_toast%%'
          AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
          AND has_column_privilege(%s, c.oid, a.attnum, p.privilege)
        """, (role,)).fetchall()
    expected = {(schema, table, column, privilege)
                for (schema, table, privilege), columns in grants.items() for column in columns}
    unsafe = connection.execute("""
        SELECT has_database_privilege(%s, current_database(), 'CREATE')
          OR EXISTS (SELECT 1 FROM pg_namespace
                     WHERE nspname NOT LIKE 'pg_temp_%%' AND has_schema_privilege(%s, oid, 'CREATE'))
          OR EXISTS (
              SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
              WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
                AND n.nspname NOT LIKE 'pg_toast%%'
                AND CASE WHEN c.relkind = 'S' THEN
                    has_sequence_privilege(%s, c.oid, 'USAGE, SELECT, UPDATE')
                WHEN c.relkind IN ('r', 'p', 'v', 'm', 'f') THEN
                    has_table_privilege(%s, c.oid, 'DELETE, TRUNCATE, TRIGGER')
                ELSE false END)
        """, (role, role, role, role)).fetchone()[0]
    if set(rows) != expected or unsafe:
        raise ValueError("Effective PostgreSQL grants violate reviewer isolation.")


def main():
    password = os.getenv("REVIEWER_DB_PASSWORD")
    mcp_password = os.getenv("REVIEWER_MCP_DB_PASSWORD")
    other_passwords = {os.getenv(k) for k in ("PGPASSWORD", "MCP_DB_PASSWORD", "SUPPORT_DB_PASSWORD")}
    if not password or password in other_passwords or (mcp_password and mcp_password in other_passwords | {password}):
        print("Set a nonempty reviewer password distinct from other database passwords.")
        return 1
    try:
        with psycopg.connect(connect_timeout=5) as conn:
            provision(conn, password)
            if mcp_password:
                provision_mcp(conn, mcp_password, "pulse_reviewer_mcp")
    except ValueError as error:
        print(str(error))
        return 1
    except psycopg.Error:
        print("Reviewer provisioning failed. Check database readiness and support trace provisioning.")
        return 1
    print("Reviewer role and tables are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
