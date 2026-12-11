"""Provision and audit the support writer role from a separate owner process."""

import os
from pathlib import Path

import psycopg
from psycopg import sql

from pulse_support.storage import SCHEMA, TABLES, WRITER


def provision(connection, password, role=WRITER):
    if not password:
        raise ValueError("A separate support trace writer password is required.")
    writer = sql.Identifier(role)
    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(81203017)")
        if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
            connection.execute(sql.SQL("CREATE ROLE {}").format(writer))
        unsafe_role = connection.execute(
            """SELECT 1 FROM pg_roles r WHERE rolname = %s AND (
                 EXISTS (SELECT 1 FROM pg_auth_members WHERE member = r.oid)
                 OR EXISTS (
                    SELECT 1 FROM pg_shdepend
                    WHERE refclassid = 'pg_authid'::regclass AND refobjid = r.oid AND deptype = 'o'
                 )
               )""",
            (role,),
        ).fetchone()
        if unsafe_role:
            raise ValueError("The trace writer must have no role memberships or object ownership.")
        connection.execute(sql.SQL(
            "ALTER ROLE {} LOGIN NOSUPERUSER NOINHERIT NOCREATEDB NOCREATEROLE "
            "NOREPLICATION NOBYPASSRLS PASSWORD {}"
        ).format(writer, sql.Literal(password)))
        connection.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        database = connection.execute("SELECT current_database()").fetchone()[0]
        connection.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(database), writer,
        ))
        connection.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC, {}").format(
            sql.Identifier(SCHEMA), writer,
        ))
        connection.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
            sql.Identifier(SCHEMA), writer,
        ))
        for table in TABLES:
            relation = sql.Identifier(SCHEMA, table)
            connection.execute(sql.SQL("REVOKE ALL ON {} FROM PUBLIC, {}").format(relation, writer))
            connection.execute(sql.SQL("GRANT INSERT ON {} TO {}").format(relation, writer))
        unauthorized = connection.execute(
            """WITH relations AS MATERIALIZED (
                   SELECT c.oid, c.relname, n.nspname
                   FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                   WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
                     AND n.nspname NOT LIKE 'pg_toast%%'
                     AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
               )
               SELECT 1 FROM relations
               WHERE has_any_column_privilege(%s, oid, 'SELECT, UPDATE, REFERENCES')
                  OR has_table_privilege(%s, oid, 'DELETE, TRUNCATE, TRIGGER')
                  OR (NOT (nspname = %s AND relname = ANY(%s))
                      AND has_any_column_privilege(%s, oid, 'INSERT'))
               LIMIT 1""",
            (role, role, SCHEMA, list(TABLES), role),
        ).fetchone()
        can_create = connection.execute(
            """SELECT has_database_privilege(%s, current_database(), 'CREATE')
                   OR EXISTS (SELECT 1 FROM pg_namespace
                              WHERE has_schema_privilege(%s, oid, 'CREATE')
                                AND nspname NOT LIKE 'pg_temp_%%')""",
            (role, role),
        ).fetchone()[0]
        can_use_sequence = connection.execute(
            """SELECT 1 FROM pg_class
               WHERE CASE WHEN relkind = 'S'
                   THEN has_sequence_privilege(%s, oid, 'USAGE, SELECT, UPDATE')
                   ELSE false END
               LIMIT 1""",
            (role,),
        ).fetchone()
        if unauthorized or can_create or can_use_sequence:
            raise ValueError("Existing PostgreSQL grants violate trace writer isolation.")


def main():
    password = os.getenv("SUPPORT_DB_PASSWORD", "")
    if not password or password in (os.getenv("PGPASSWORD"), os.getenv("MCP_DB_PASSWORD")):
        print("Set a nonempty support writer password distinct from other database passwords.")
        return 1
    try:
        with psycopg.connect(connect_timeout=5) as connection:
            provision(connection, password)
    except ValueError as error:
        print(str(error))
        return 1
    except psycopg.Error:
        print("Support trace provisioning failed. Check database readiness and owner permissions.")
        return 1
    print("Support trace writer and tables are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
