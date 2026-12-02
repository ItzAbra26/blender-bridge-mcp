"""The MCP server over real stdio, as a client (Claude, Cursor...) would use it."""
import json
import os
import sys

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EXPECTED_TOOLS = {
    "blender_status", "get_scene_info", "execute_blender_code", "get_viewport_screenshot", "undo",
    "list_asset_sources", "search_assets", "get_asset_info", "download_asset", "list_downloaded_assets",
    "list_pack_models", "import_asset", "set_animation",
}


def _payload(result):
    if getattr(result, "structured_content", None):
        return result.structured_content.get("result", result.structured_content)
    return json.loads(result.content[0].text)


async def _session_run(fn):
    params = StdioServerParameters(command=sys.executable, args=["-m", "blender_bridge_mcp"], env=dict(os.environ))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await fn(session)


def test_stdio_server_lists_tools_and_reports_disconnected():
    async def check(session):
        names = {t.name for t in (await session.list_tools()).tools}
        assert names == EXPECTED_TOOLS
        status = _payload(await session.call_tool("blender_status", {}))
        assert status["blender"]["ok"] is False
        assert "Connect" in status["blender"]["error"]
        scene = _payload(await session.call_tool("get_scene_info", {}))
        assert scene["ok"] is False
        sources = _payload(await session.call_tool("list_asset_sources", {}))
        assert set(sources) == {"polyhaven", "ambientcg", "kenney", "quaternius", "sketchfab"}
        assert sources["sketchfab"]["enabled"] is False
    anyio.run(_session_run, check)
