import asyncio
import sys
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import psycopg
from psycopg import sql
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import NoopAnalytics
from app.models import TodoList, User
from app.seed import seed_demo
from app.services import Pulse
from pulse_mcp.provision import provision


@pytest.fixture
def mcp_database(engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL permissions.")
    password = "synthetic-pulse-mcp-test-password"
    seed_demo(engine, "synthetic-pulse-demo-password")
    with Session(engine) as db:
        alice, _, carol = db.scalars(select(User.id).order_by(User.id)).all()
        shared = db.scalar(select(TodoList.id).where(TodoList.title == "Launch checklist"))
        pulse = Pulse(db, NoopAnalytics())
        pulse.share(alice, shared, "carol@example.com")
        for index in range(23):
            item = pulse.create_list(carol, f"Paid demo list {index}")
            pulse.share(carol, item, "bob@example.com")

    owner = engine.url.translate_connect_args(username="user", database="dbname")
    role = f"pulse_mcp_test_{uuid4().hex}"
    with psycopg.connect(**owner, autocommit=True) as connection:
        provision(connection, password, role)
        try:
            provision(connection, password, role)
            yield {**owner, "user": role, "password": password}, alice, shared
        finally:
            connection.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
            connection.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
            connection.execute(
                "DROP VIEW pulse_support.accounts, pulse_support.shared_lists, "
                "pulse_support.task_summaries"
            )
            connection.execute("DROP SCHEMA pulse_support")


def test_seeded_tools_over_actual_mcp_stdio(mcp_database):
    connection, alice, shared = mcp_database
    env = {
        "MCP_DB_HOST": connection["host"],
        "MCP_DB_PORT": str(connection.get("port", 5432)),
        "MCP_DB_NAME": connection["dbname"],
        "MCP_DB_USER": connection["user"],
        "MCP_DB_PASSWORD": connection["password"],
    }

    async def verify():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "pulse_mcp.server"], env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                names = {tool.name for tool in tools}
                assert names == {
                    "get_user_account", "get_user_sharing_status", "get_user_task_summary",
                }
                assert all(tool.annotations.readOnlyHint for tool in tools)

                async def call(name, email):
                    result = await session.call_tool(name, {"email": email})
                    assert not result.isError
                    assert result.structuredContent is not None
                    return result.structuredContent

                account = await call("get_user_account", " ALICE@example.com ")
                assert account == {
                    "exists": True, "plan": "free", "user_id": alice,
                    "sources": [{"relation": "pulse_support.accounts", "user_id": alice}],
                }
                sharing = await call("get_user_sharing_status", "alice@example.com")
                assert sharing["plan"] == "free"
                assert sharing["distinct_shared_lists"] == 1
                assert sharing["sharing_limit"] == 1
                assert sharing["remaining_capacity"] == 0
                assert sharing["shared_list_ids"] == [shared]
                assert sharing["truncated"] is False

                paid = await call("get_user_sharing_status", "carol@example.com")
                assert paid["plan"] == "paid"
                assert paid["sharing_limit"] is None and paid["remaining_capacity"] is None
                assert paid["distinct_shared_lists"] == 23
                assert paid["truncated"] is True
                assert len(paid["shared_list_ids"]) == paid["shared_list_ids_limit"] == 20
                assert paid["shared_list_ids"] == sorted(set(paid["shared_list_ids"]))

                summary = await call("get_user_task_summary", "alice@example.com")
                assert summary["user_id"] == alice
                assert summary["owned_lists"] == 2
                assert summary["total_tasks"] == 3
                assert summary["completed_tasks"] == 1
                assert summary["outstanding_tasks"] == 2
                bob = await call("get_user_task_summary", "bob@example.com")
                assert bob["owned_lists"] == bob["total_tasks"] == 0
                for name in names:
                    assert (await call(name, "absent@example.com"))["exists"] is False
                    assert (await call(name, "bad email"))["error"] == "invalid_email"
                    assert (await call(name, "x" * 255 + "@example.com"))["error"] == "invalid_email"
                assert (await call("get_user_account", "alice'--@example.com"))["exists"] is False

    asyncio.run(verify())


def test_role_enforces_access_with_read_only_default_disabled(mcp_database):
    connection, _, _ = mcp_database
    with psycopg.connect(**connection, autocommit=True) as reader:
        assert reader.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"
        reader.execute("SET default_transaction_read_only = off")
        assert reader.execute("SELECT count(*) FROM pulse_support.accounts").fetchone()[0] == 3
        for statement in (
            "SELECT password_hash FROM public.users",
            "SELECT id FROM public.users",
            "SELECT * FROM public.todo_lists",
            "SELECT * FROM public.list_shares",
            "SELECT * FROM public.tasks",
            "SELECT * FROM public.demo_seeds",
            "INSERT INTO public.users (email, password_hash, plan) VALUES ('x', 'x', 'free')",
            "UPDATE public.users SET plan = 'paid'",
            "DELETE FROM public.tasks",
            "INSERT INTO pulse_support.accounts (email, plan) VALUES ('x', 'free')",
            "UPDATE pulse_support.accounts SET plan = 'paid'",
            "DELETE FROM pulse_support.accounts",
            "CREATE TABLE pulse_support.forbidden (id integer)",
            "SET ROLE pg_read_all_data",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                reader.execute(statement)
        with pytest.raises(psycopg.errors.UndefinedColumn):
            reader.execute("SELECT password_hash FROM pulse_support.accounts")


def test_connection_error_response_is_sanitized(monkeypatch):
    from pulse_mcp import server

    def fail(**_):
        raise psycopg.OperationalError("private connection detail")

    monkeypatch.setenv("MCP_DB_PASSWORD", "synthetic-test-password")
    monkeypatch.setattr(server.psycopg, "connect", fail)
    assert server.get_user_account("alice@example.com") == {
        "error": "database_unavailable",
        "message": "Pulse database is unavailable.",
    }
