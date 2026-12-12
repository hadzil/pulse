"""Apply additive owner-only schema changes and audit effective runtime grants."""

import os
from pathlib import Path

import psycopg
from psycopg import sql

from pulse_handoff.storage import DASHBOARD, SCHEMA, operator_name
from pulse_reviewer.provision import audit


def provision(connection, dashboard_password, operator, operator_password):
    if not dashboard_password or not operator_password or dashboard_password == operator_password:
        raise ValueError("Set distinct dashboard and operator passwords.")
    if operator == DASHBOARD:
        raise ValueError("Dashboard and operator roles must be distinct.")
    runtime = (
        (DASHBOARD, dashboard_password, ("review_index", "review_details")),
        (operator, operator_password, ("correction_details",)),
    )
    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(81203033)")
        connection.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        schema = sql.Identifier(SCHEMA)
        connection.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC").format(schema))
        connection.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM PUBLIC").format(schema))
        for role, password, views in runtime:
            login = sql.Identifier(role)
            if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
                connection.execute(sql.SQL("CREATE ROLE {}").format(login))
            if connection.execute("""
                SELECT 1 FROM pg_roles r WHERE rolname = %s AND (
                    EXISTS (SELECT 1 FROM pg_auth_members WHERE member = r.oid)
                    OR EXISTS (SELECT 1 FROM pg_shdepend WHERE refclassid = 'pg_authid'::regclass
                               AND refobjid = r.oid AND deptype = 'o'))
                """, (role,)).fetchone():
                raise ValueError("Handoff roles cannot own objects or have role memberships.")
            connection.execute(sql.SQL(
                "ALTER ROLE {} LOGIN NOSUPERUSER NOINHERIT NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(login, sql.Literal(password)))
            dbname = connection.execute("SELECT current_database()").fetchone()[0]
            connection.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(dbname), login))
            connection.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(schema, login))
            connection.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, login))
            connection.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(schema, login))
            grants = {}
            for view in views:
                connection.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(sql.Identifier(SCHEMA, view), login))
                grants[(SCHEMA, view, "SELECT")] = [
                    row[0] for row in connection.execute(
                        """SELECT column_name FROM information_schema.columns
                           WHERE table_schema = %s AND table_name = %s""", (SCHEMA, view))
                ]
            if role == operator:
                connection.execute(sql.SQL(
                    "GRANT INSERT (correction_id, decision) ON pulse_review_handoff.decisions TO {}"
                ).format(login))
                grants[(SCHEMA, "decisions", "INSERT")] = ["correction_id", "decision"]
            audit(connection, role, grants)
        unauthorized = connection.execute("""
            SELECT rolname FROM pg_roles
            WHERE rolname IN ('pulse_support_writer', 'pulse_reviewer', 'pulse_mcp_reader', 'pulse_reviewer_mcp')
              AND (has_any_column_privilege(oid, 'pulse_review_handoff.decisions', 'INSERT, UPDATE')
                   OR has_table_privilege(oid, 'pulse_review_handoff.decisions', 'DELETE, TRUNCATE, TRIGGER'))
            """).fetchone()
        if unauthorized:
            raise ValueError("An agent has decision-writing privileges.")


def main():
    dashboard = os.getenv("HANDOFF_DASHBOARD_PASSWORD")
    operator = os.getenv("HANDOFF_OPERATOR_PASSWORD")
    if os.getenv("PGPASSWORD") in {dashboard, operator}:
        print("Use distinct owner and handoff passwords.")
        return 1
    try:
        with psycopg.connect(connect_timeout=5) as conn:
            provision(conn, dashboard, operator_name(), operator)
    except (ValueError, psycopg.Error):
        print("Handoff provisioning failed. Check reviewer schema, role configuration, and database grants.")
        return 1
    print("Handoff roles and schema are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
