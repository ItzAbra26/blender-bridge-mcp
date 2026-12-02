# Contributing

```bash
git clone https://github.com/ItzAbra26/blender-bridge-mcp
cd blender-bridge-mcp
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

ruff check .
pytest -m "not network"          # fast, offline
pytest -m network                # hits the real asset APIs
BLENDER_PATH=/path/to/blender pytest tests/test_blender.py   # runs the add-on inside Blender
```

Project layout:

| Path | What |
|---|---|
| `blender_addon/blender_bridge/` | The Blender extension (runs inside Blender, stdlib + bpy only) |
| `src/blender_bridge_mcp/server.py` | MCP server: tool definitions |
| `src/blender_bridge_mcp/ops.py` | Operations shared by the server and the CLI |
| `src/blender_bridge_mcp/sources/` | One module per asset source |
| `src/blender_bridge_mcp/library.py` | Downloads, safe extraction, local library |
| `src/blender_bridge_mcp/blender_side/bpy_assets.py` | Code sent into Blender to import assets |
| `skills/blender-bridge/SKILL.md` | Workflow skill for Claude Code |
| `.claude-plugin/` | Claude Code plugin + marketplace manifests |

Adding a source: create `sources/<name>.py` with `search()` and `plan()` returning an
`AssetPlan`, register it in `sources/__init__.py`, and add offline tests with canned responses.
Respect each site's terms and robots.txt - never work around download protections.
