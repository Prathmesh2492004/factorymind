"""Talks to the MCP server over stdio like Claude Desktop would, against the running API.

Run with FM_INTEGRATION=1 and FACTORYMIND_API pointing at the backend (e.g. http://backend:8000).
"""

import asyncio
import os
import sys

import pytest

pytestmark = pytest.mark.skipif(os.getenv("FM_INTEGRATION") != "1", reason="needs the running backend")


async def session_run():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"], env=dict(os.environ))
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        names = {t.name for t in (await session.list_tools()).tools}
        assert {"plant_status", "list_anomalies", "list_incidents", "get_incident", "sensor_history",
                "search_knowledge", "spare_parts"} <= names
        status = (await session.call_tool("plant_status", {})).content[0].text
        assert "pump-1" in status and "rpm" in status
        kb = (await session.call_tool("search_knowledge", {"query": "bearing wear vibration", "machine_type": "pump"}))
        assert "Bearing" in kb.content[0].text
        hist = (await session.call_tool("sensor_history", {"machine_id": "motor-1", "minutes": 10})).content[0].text
        assert hist.startswith("motor-1, last 10 min")


def test_mcp_server_over_stdio():
    asyncio.run(session_run())
