"""Provision the Pulse MCP database role and views as the schema owner."""

import os
from pathlib import Path

import psycopg
from psycopg import sql


ROLE = "pulse_mcp_reader"
VIEWS = ("accounts", "shared_lists", "task_summaries")


def provision(connection, password, role=ROLE):
    if not password:
        raise ValueError("MCP_DB_PASSWORD is required.")
    identifier = sql.Identifier(role)
    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(81203010)")
        if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
            connection.execute(sql.SQL("CREATE ROLE {}").format(identifier))
        if connection.execute(
            """SELECT 1 FROM pg_auth_members
               WHERE member = (SELECT oid FROM pg_roles WHERE rolname = %s)""",
            (role,),
        ).fetchone():
            raise ValueError("The MCP role must have no role memberships.")
        if connection.execute(
            """SELECT 1 FROM pg_shdepend
               WHERE refclassid = 'pg_authid'::regclass
                 AND refobjid = (SELECT oid FROM pg_roles WHERE rolname = %s)
                 AND deptype = 'o'
                 AND dbid IN (0, (SELECT oid FROM pg_database WHERE datname = current_database()))
               LIMIT 1""",
            (role,),
        ).fetchone():
            raise ValueError("The MCP role must not own database objects.")

        connection.execute(sql.SQL(
            "ALTER ROLE {} LOGIN NOSUPERUSER NOINHERIT NOCREATEDB NOCREATEROLE "
            "NOREPLICATION NOBYPASSRLS PASSWORD {}"
        ).format(identifier, sql.Literal(password)))
        connection.execute(sql.SQL(
            "ALTER ROLE {} SET default_transaction_read_only = on"
        ).format(identifier))
        connection.execute(Path(__file__).with_name("views.sql").read_text(encoding="utf-8"))
        database = connection.execute("SELECT current_database()").fetchone()[0]
        connection.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(database), identifier,
        ))
        connection.execute(sql.SQL("REVOKE ALL ON SCHEMA pulse_support FROM PUBLIC, {}").format(
            identifier,
        ))
        connection.execute(sql.SQL("GRANT USAGE ON SCHEMA pulse_support TO {}").format(identifier))
        for view in VIEWS:
            relation = sql.Identifier("pulse_support", view)
            connection.execute(sql.SQL("REVOKE ALL ON {} FROM PUBLIC, {}").format(
                relation, identifier,
            ))
            connection.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(relation, identifier))

        # Fail provisioning if existing grants (including PUBLIC) undermine isolation.
        unexpected = connection.execute(
            """
            SELECT 1
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
              AND n.nspname NOT LIKE 'pg_toast%%'
              AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
              AND (
                 (NOT (n.nspname = 'pulse_support' AND c.relname = ANY(%s))
                  AND has_any_column_privilege(%s, c.oid, 'SELECT'))
                 OR has_any_column_privilege(%s, c.oid, 'INSERT, UPDATE, REFERENCES')
                 OR has_table_privilege(%s, c.oid, 'DELETE, TRUNCATE, TRIGGER')
              )
            LIMIT 1
            """,
            (list(VIEWS), role, role, role),
        ).fetchone()
        if unexpected or connection.execute(
            """
            SELECT has_database_privilege(%s, current_database(), 'CREATE')
                OR EXISTS (
                    SELECT 1 FROM pg_namespace
                    WHERE has_schema_privilege(%s, oid, 'CREATE')
                      AND nspname NOT LIKE 'pg_temp_%%'
                )
            """, (role, role),
        ).fetchone()[0]:
            raise ValueError("Existing PostgreSQL grants violate MCP role isolation.")
        if connection.execute(
            """SELECT 1 FROM pg_class
               WHERE CASE WHEN relkind = 'S'
                   THEN has_sequence_privilege(%s, oid, 'USAGE, SELECT, UPDATE')
                   ELSE false END
               LIMIT 1""",
            (role,),
        ).fetchone():
            raise ValueError("Existing PostgreSQL sequence grants violate MCP role isolation.")


def main():
    password = os.getenv("MCP_DB_PASSWORD", "")
    admin_password = os.getenv("PGPASSWORD")
    if not password or password == admin_password:
        print("Set a nonempty MCP_DB_PASSWORD distinct from the application password.")
        return 1
    try:
        with psycopg.connect(connect_timeout=5) as connection:
            provision(connection, password)
    except ValueError as error:
        print(str(error))
        return 1
    except psycopg.Error:
        print("MCP provisioning failed. Check database readiness and schema-owner permissions.")
        return 1
    print("Pulse MCP database role and views are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
