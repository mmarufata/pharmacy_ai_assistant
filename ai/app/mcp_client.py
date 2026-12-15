
"""MCP istemcisi: AI uygulaması ile MCP Server arasındaki iletişim."""

import asyncio
import sys
import json
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_DIR = PROJECT_ROOT / "db"
# Cross-platform MCP Python interpreter selection.
if sys.platform == "win32":
    db_python = DB_DIR / ".venv" / "Scripts" / "python.exe"
else:
    db_python = DB_DIR / ".venv" / "bin" / "python"

DB_PYTHON = db_python if db_python.is_file() else Path(sys.executable)


class MCPClientError(RuntimeError):
    """MCP iletişim hataları."""
    pass


async def _call_tool(
    tool_name: str,
    arguments: dict | None = None
) -> dict:

    server_params = StdioServerParameters(
        command=str(DB_PYTHON),
        args=["-m", "app.mcp_server.server"],
        cwd=str(DB_DIR),
        env={}
    )

    try:
        async with stdio_client(server_params) as (
            read_stream,
            write_stream
        ):
            async with ClientSession(
                read_stream,
                write_stream
            ) as session:

                await session.initialize()

                result = await session.call_tool(
                    tool_name,
                    arguments=arguments or {}
                )

                if result.isError:
                    raise MCPClientError(
                        "MCP aracı çalıştırılamadı."
                    )

                data = result.structuredContent

                if isinstance(data, dict):
                    if isinstance(data.get("result"), dict):
                        return data["result"]

                    return data

                for item in result.content:
                    if getattr(item, "type", None) == "text":
                        parsed = json.loads(item.text)

                        if isinstance(parsed, dict):
                            return parsed

                raise MCPClientError(
                    "MCP yanıt formatı geçersiz."
                )

    except MCPClientError:
        raise

    except Exception as exc:
        raise MCPClientError(
            "MCP Server ile iletişim kurulamadı."
        ) from exc


def call_tool(
    tool_name: str,
    arguments: dict | None = None
) -> dict:

    return asyncio.run(
        _call_tool(tool_name, arguments)
    )


def get_database_schema(
    user_id: int | None = None
) -> dict:

    return call_tool(
        "get_database_schema",
        {"user_id": user_id}
    )


def get_table_info(
    table_name: str,
    user_id: int | None = None
) -> dict:

    return call_tool(
        "get_table_info",
        {
            "table_name": table_name,
            "user_id": user_id
        }
    )


def execute_readonly_sql(
    sql: str,
    user_id: int | None = None
) -> dict:

    return call_tool(
        "execute_readonly_sql",
        {
            "sql": sql,
            "user_id": user_id
        }
    )


def get_database_statistics(
    user_id: int | None = None
) -> dict:

    return call_tool(
        "get_database_statistics",
        {"user_id": user_id}
    )
