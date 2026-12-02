"""End-to-end test of the add-on + Python client inside a real Blender (background mode).

Background Blender does not run timers, so this script plays the role of Blender's event loop:
it starts the bridge, runs the real client in a thread and pumps the queue on the main thread.

  blender -b --factory-startup --python tests/blender/bridge_e2e.py
"""
import json
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BLENDER_BRIDGE_HOME", tempfile.mkdtemp(prefix="bridge_home_"))
sys.path.insert(0, os.path.join(ROOT, "blender_addon"))
sys.path.insert(0, os.path.join(ROOT, "src"))

import blender_bridge as addon
import bpy

from blender_bridge_mcp import bridge, config, ops

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"\n     {detail}"))
    if not cond:
        failures.append(name)


def pumped(fn):
    box = {}

    def target():
        try:
            box["r"] = fn()
        except Exception as e:  # surfaced in the check
            box["r"] = e
    t = threading.Thread(target=target)
    t.start()
    while t.is_alive():
        addon._process_queue()
        time.sleep(0.01)
    return box["r"]


addon.register()
addon.start()
conn = json.loads(config.CONNECTION_FILE.read_text(encoding="utf-8"))
check("connection file written", conn["port"] == addon.S.port and len(conn["token"]) > 30)

r = pumped(ops.status)
check("status via bridge", r["blender"].get("ok") and r["blender"]["protocol"] == 1, r)

n0 = len(bpy.data.objects)
code = ("bpy.ops.mesh.primitive_cube_add(size=2, location=(1, 2, 3))\n"
        "o = C.active_object; o.name = 'AICube'\nprint('made', o.name)\n"
        "result = {'name': o.name, 'loc': list(o.location)}\n")
r = pumped(lambda: ops.execute(code, "Make cube"))
check("execute creates object", r["ok"] and "AICube" in bpy.data.objects, r)
check("stdout captured", "made AICube" in r["output"], r)
check("result returned", r["result"]["loc"] == [1.0, 2.0, 3.0], r)

r = pumped(lambda: ops.execute("1/0", "Boom"))
check("errors returned, bridge survives", not r["ok"] and "ZeroDivisionError" in r["error"], r)

r = pumped(lambda: ops.execute("result = len(D.objects)", "count", undo=False))
check("read-only query has no undo step", r["undo"] is False and r["result"] == n0 + 1, r)

r = pumped(ops.scene_info)
cube = next((o for o in r.get("objects", []) if o["name"] == "AICube"), {})
check("scene info", cube.get("dimensions") == [2.0, 2.0, 2.0] and cube.get("vertices") == 8, cube)

r = pumped(lambda: ops.screenshot(800))
check("screenshot without a window fails cleanly", not r["ok"] and "viewport" in r["error"], r)

good = conn["token"]
config.CONNECTION_FILE.write_text(json.dumps(dict(conn, token="wrong")), encoding="utf-8")
r = pumped(lambda: bridge.send("ping"))
check("wrong token rejected", r == {"ok": False, "error": "Invalid token"}, r)
config.CONNECTION_FILE.write_text(json.dumps(conn), encoding="utf-8")

check("panel activity log", [(e["ok"], e["query"]) for e in addon.S.log]
      == [(True, False), (False, False), (True, True)], addon.S.log)

addon.stop()
check("disconnect deletes connection file", not config.CONNECTION_FILE.exists())
try:
    bridge.send("ping")
    check("client explains how to connect", False)
except bridge.BridgeError as e:
    check("client explains how to connect", "Connect" in str(e), e)
addon.unregister()

print("\nRESULT:", "ALL PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
