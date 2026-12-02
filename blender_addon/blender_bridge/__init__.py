# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender Bridge: lets an AI assistant (through the Blender Bridge MCP server) work live in Blender.

Security model
--------------
* Listens on 127.0.0.1 only - no other machine on the network can connect.
* A fresh random token is generated every time you press "Connect"; requests without it are
  rejected. The token lives in ~/.blender_bridge/connection.json and is deleted on disconnect.
* No telemetry, no internet access. Nothing starts until you press "Connect".
* Every executed snippet becomes one undo step (Ctrl+Z), and the panel shows the last code run.

How it works
------------
A background thread only reads/writes the socket and queues requests. A Blender timer executes
them on the main thread (the only place where bpy is safe), so the UI never runs bpy from a thread.
"""

import atexit
import contextlib
import hmac
import io
import json
import math
import os
import queue
import secrets
import socket
import threading
import time
import traceback
from datetime import datetime

import bpy
import mathutils

CONN_DIR = os.environ.get("BLENDER_BRIDGE_HOME") or os.path.join(os.path.expanduser("~"), ".blender_bridge")
CONN_FILE = os.path.join(CONN_DIR, "connection.json")
PROTOCOL = 1

MAX_REQUEST = 32 * 1024 * 1024   # bytes per request
MAX_OUTPUT = 200_000             # characters of captured output returned
MAX_WAIT = 900                   # seconds a request may wait for Blender
LOG_SIZE = 20


class _State:
    def __init__(self):
        self.running = False
        self.sock = None
        self.thread = None
        self.stop = threading.Event()
        self.token = None
        self.port = None
        self.jobs = queue.Queue()
        self.count = 0
        self.log = []            # {"time", "title", "ok", "query"}
        self.last_code = ""
        self.last_title = ""


S = _State()


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _ui_context():
    """Context of the largest 3D viewport, so bpy.ops behaves as if used by hand."""
    wm = bpy.context.window_manager
    best = None
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type != "VIEW_3D":
                continue
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            size = area.width * area.height
            if region and (best is None or size > best[0]):
                best = (size, win, area, region)
    if best:
        _, win, area, region = best
        return {"window": win, "screen": win.screen, "area": area, "region": region}
    if wm.windows:
        win = wm.windows[0]
        return {"window": win, "screen": win.screen}
    return {}


def _redraw():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            area.tag_redraw()


def _jsonable(value):
    return json.loads(json.dumps(value, default=repr, ensure_ascii=False))


def _r(v, n=3):
    return [round(x, n) for x in v]


def _log(title, ok, query=False):
    S.log.append({"time": datetime.now().strftime("%H:%M:%S"), "title": title, "ok": ok, "query": query})
    del S.log[:-LOG_SIZE]


# --------------------------------------------------------------------------
# Commands (run on the main thread)
# --------------------------------------------------------------------------

def cmd_ping(args):
    return {"ok": True, "protocol": PROTOCOL, "blender": bpy.app.version_string,
            "file": bpy.data.filepath or None, "unsaved_changes": bpy.data.is_dirty,
            "objects": len(bpy.data.objects)}


def cmd_scene(args):
    limit = int(args.get("limit", 300))
    with bpy.context.temp_override(**_ui_context()):
        ctx = bpy.context
        scene = ctx.scene
        objects = []
        for o in list(scene.objects)[:limit]:
            d = {"name": o.name, "type": o.type, "location": _r(o.location),
                 "rotation_deg": [round(math.degrees(a), 1) for a in o.rotation_euler],
                 "scale": _r(o.scale), "dimensions": _r(o.dimensions),
                 "collections": [c.name for c in o.users_collection]}
            if o.parent:
                d["parent"] = o.parent.name
            try:
                if o.hide_get():
                    d["hidden"] = True
                if o.select_get():
                    d["selected"] = True
            except RuntimeError:
                pass
            if o.material_slots:
                d["materials"] = [s.material.name if s.material else None for s in o.material_slots]
            if o.modifiers:
                d["modifiers"] = [f"{m.name} ({m.type})" for m in o.modifiers]
            if o.type == "MESH":
                d["vertices"] = len(o.data.vertices)
                d["faces"] = len(o.data.polygons)
            if o.animation_data and (o.animation_data.action or o.animation_data.nla_tracks):
                d["animated"] = True
            objects.append(d)
        info = {
            "ok": True, "file": bpy.data.filepath or None, "unsaved_changes": bpy.data.is_dirty,
            "scene": scene.name, "mode": ctx.mode,
            "active": ctx.active_object.name if ctx.active_object else None,
            "selected": [o.name for o in (ctx.selected_objects or [])],
            "frames": {"current": scene.frame_current, "start": scene.frame_start,
                       "end": scene.frame_end, "fps": scene.render.fps},
            "render": {"engine": scene.render.engine,
                       "resolution": [scene.render.resolution_x, scene.render.resolution_y,
                                      scene.render.resolution_percentage]},
            "camera": scene.camera.name if scene.camera else None,
            "world": scene.world.name if scene.world else None,
            "object_count": len(scene.objects), "objects": objects,
        }
        if len(scene.objects) > limit:
            info["note"] = f"Only {limit} of {len(scene.objects)} objects listed"
        space = getattr(ctx, "space_data", None)
        if space and space.type == "VIEW_3D":
            info["viewport"] = {"shading": space.shading.type, "view": space.region_3d.view_perspective}
        return info


def cmd_execute(args):
    code = args.get("code", "")
    title = (args.get("title") or "code").strip().splitlines()[0][:60] or "code"
    with_undo = bool(args.get("undo", True))  # False = read-only query, no undo step
    S.last_code = code.strip("\r\n")
    S.last_title = title

    namespace = {"__name__": "__blender_bridge__", "bpy": bpy, "C": bpy.context, "D": bpy.data,
                 "math": math, "mathutils": mathutils, "Vector": mathutils.Vector,
                 "Matrix": mathutils.Matrix, "Euler": mathutils.Euler}
    out = io.StringIO()
    error = None
    t0 = time.time()
    with bpy.context.temp_override(**_ui_context()):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                exec(compile(code, "<blender_bridge>", "exec"), namespace)
            except (Exception, SystemExit):
                error = traceback.format_exc()
        # Push the undo step even on error, so Ctrl+Z also reverts half-applied changes.
        undo = with_undo
        if with_undo:
            try:
                bpy.ops.ed.undo_push(message=f"AI: {title}")
            except Exception as e:
                undo = f"Could not push undo step: {e}"
    text = out.getvalue()
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + f"\n... (output truncated, {len(text)} characters)"
    _log(title, error is None, query=not with_undo)
    res = {"ok": error is None, "output": text, "seconds": round(time.time() - t0, 3), "undo": undo}
    if error:
        res["error"] = error
    if "result" in namespace:
        res["result"] = _jsonable(namespace["result"])
    return res


def cmd_screenshot(args):
    path = os.path.abspath(args["path"])
    mode = args.get("mode", "viewport")
    max_width = int(args.get("max_width", 0) or 0)
    ctx = _ui_context()
    if bpy.app.background or "area" not in ctx:
        return {"ok": False, "error": "No 3D viewport is open in Blender"}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    with bpy.context.temp_override(**ctx):
        if mode == "render":
            # OpenGL render of the viewport: no grid/gizmos, current shading
            bpy.ops.render.opengl(view_context=True)
            bpy.data.images["Render Result"].save_render(path)
        else:
            # Exactly what the user sees in the 3D viewport (overlays included)
            bpy.ops.screen.screenshot_area(filepath=path, check_existing=False)
    if not os.path.exists(path):
        return {"ok": False, "error": "Blender did not write the screenshot"}
    if max_width:
        img = bpy.data.images.load(path, check_existing=False)
        try:
            w, h = img.size
            if w > max_width:
                img.scale(max_width, max(1, round(h * max_width / w)))
                img.filepath_raw = path
                img.file_format = "PNG"
                img.save()
            size = list(img.size)
        finally:
            bpy.data.images.remove(img)
    else:
        size = [ctx["area"].width, ctx["area"].height]
    return {"ok": True, "path": path, "mode": mode, "size": size}


def cmd_undo(args):
    steps = max(1, min(int(args.get("steps", 1)), 50))
    with bpy.context.temp_override(**_ui_context()):
        for _ in range(steps):
            bpy.ops.ed.undo()
    _log(f"undo x{steps}", True)
    return {"ok": True, "steps": steps}


COMMANDS = {"ping": cmd_ping, "scene": cmd_scene, "execute": cmd_execute,
            "screenshot": cmd_screenshot, "undo": cmd_undo}


# --------------------------------------------------------------------------
# Server thread (socket I/O only - never touches bpy)
# --------------------------------------------------------------------------

def _send(conn, data):
    conn.sendall(json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\n")


def _read_line(conn):
    conn.settimeout(15)
    buf = bytearray()
    while b"\n" not in buf:
        chunk = conn.recv(65536)
        if not chunk:
            break
        buf += chunk
        if len(buf) > MAX_REQUEST:
            raise ValueError("Request too large")
    return json.loads(bytes(buf).split(b"\n", 1)[0].decode("utf-8"))


def _handle(conn, token):
    req = _read_line(conn)
    given = str(req.get("token", "")) if isinstance(req, dict) else ""
    if not hmac.compare_digest(given.encode("utf-8"), token.encode("utf-8")):
        time.sleep(0.5)
        _send(conn, {"ok": False, "error": "Invalid token"})
        return
    command = req.get("command")
    if command not in COMMANDS:
        _send(conn, {"ok": False, "error": f"Unknown command: {command}", "commands": sorted(COMMANDS)})
        return
    wait = max(1.0, min(float(req.get("timeout", 120)), MAX_WAIT))
    job = {"command": command, "args": req.get("args") or {}, "done": threading.Event(),
           "res": None, "cancelled": False}
    S.jobs.put(job)
    if not job["done"].wait(wait):
        job["cancelled"] = True
        _send(conn, {"ok": False, "error": f"Blender did not answer within {wait:.0f} s (busy?)"})
        return
    _send(conn, job["res"])


def _serve(sock, token, stop):
    while not stop.is_set():
        try:
            conn, addr = sock.accept()
        except socket.timeout:
            continue
        except OSError:
            break
        with conn:
            if addr[0] != "127.0.0.1":
                continue
            try:
                _handle(conn, token)
            except Exception as e:
                with contextlib.suppress(Exception):
                    _send(conn, {"ok": False, "error": f"Bad request: {e}"})


def _process_queue():
    """Blender timer: runs queued commands on the main thread."""
    if not S.running:
        return None
    try:
        job = S.jobs.get_nowait()
    except queue.Empty:
        return 0.05
    if not job["cancelled"]:
        S.count += 1
        try:
            job["res"] = _jsonable(COMMANDS[job["command"]](job["args"]))
        except Exception:
            job["res"] = {"ok": False, "error": traceback.format_exc(limit=6)}
        job["done"].set()
        _redraw()
    return 0.01


def start():
    if S.running:
        return
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: nobody else can bind the same port
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(4)
    sock.settimeout(0.5)

    S.sock = sock
    S.port = sock.getsockname()[1]
    S.token = secrets.token_urlsafe(32)
    S.stop = threading.Event()
    S.jobs = queue.Queue()
    S.running = True

    os.makedirs(CONN_DIR, exist_ok=True)
    fd = os.open(CONN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"port": S.port, "token": S.token, "pid": os.getpid(), "protocol": PROTOCOL,
                   "blender": bpy.app.version_string,
                   "started": datetime.now().isoformat(timespec="seconds")}, f)

    S.thread = threading.Thread(target=_serve, args=(sock, S.token, S.stop),
                                name="BlenderBridge", daemon=True)
    S.thread.start()
    if not bpy.app.timers.is_registered(_process_queue):
        bpy.app.timers.register(_process_queue, first_interval=0.05, persistent=True)


def _remove_connection_file():
    with contextlib.suppress(Exception):
        with open(CONN_FILE, encoding="utf-8") as f:
            if json.load(f).get("token") != S.token:
                return  # belongs to another Blender instance
        os.remove(CONN_FILE)


def stop():
    if not S.running:
        return
    S.running = False
    S.stop.set()
    with contextlib.suppress(Exception):
        S.sock.close()
    if S.thread:
        S.thread.join(timeout=2)
    while True:
        try:
            job = S.jobs.get_nowait()
        except queue.Empty:
            break
        job["res"] = {"ok": False, "error": "Bridge disconnected"}
        job["done"].set()
    _remove_connection_file()
    if bpy.app.timers.is_registered(_process_queue):
        bpy.app.timers.unregister(_process_queue)
    S.sock = S.thread = S.token = S.port = None


# --------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------

class BRIDGE_OT_connect(bpy.types.Operator):
    bl_idname = "blender_bridge.connect"
    bl_label = "Connect"
    bl_description = "Start the local bridge so your AI assistant can work in this Blender session"

    def execute(self, context):
        try:
            start()
        except Exception as e:
            self.report({"ERROR"}, f"Could not start the bridge: {e}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Blender Bridge listening on 127.0.0.1:{S.port}")
        return {"FINISHED"}


class BRIDGE_OT_disconnect(bpy.types.Operator):
    bl_idname = "blender_bridge.disconnect"
    bl_label = "Disconnect"
    bl_description = "Stop the bridge and delete the session token"

    def execute(self, context):
        stop()
        self.report({"INFO"}, "Blender Bridge disconnected")
        return {"FINISHED"}


class BRIDGE_OT_show_code(bpy.types.Operator):
    bl_idname = "blender_bridge.show_code"
    bl_label = "Open Full Code"
    bl_description = "Copy the last executed code into a Text Editor datablock"

    def execute(self, context):
        name = "AI_last_code.py"
        text = bpy.data.texts.get(name) or bpy.data.texts.new(name)
        text.clear()
        text.write(f"# {S.last_title}\n{S.last_code}")
        for area in context.screen.areas:
            if area.type == "TEXT_EDITOR":
                area.spaces.active.text = text
                self.report({"INFO"}, "Opened in the Text Editor")
                break
        else:
            self.report({"INFO"}, f"Saved as text '{name}' (open it in a Text Editor)")
        return {"FINISHED"}


class BRIDGE_PT_panel(bpy.types.Panel):
    bl_label = "Blender Bridge"
    bl_idname = "BRIDGE_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Bridge"

    def draw(self, context):
        lay = self.layout
        if S.running:
            box = lay.box()
            box.label(text="Connected", icon="LINKED")
            box.label(text=f"127.0.0.1:{S.port} - local only")
            box.label(text=f"Requests: {S.count}")
            lay.operator("blender_bridge.disconnect", icon="CANCEL")
        else:
            lay.label(text="Disconnected", icon="UNLINKED")
            lay.label(text="Save your file first.", icon="INFO")
            lay.operator("blender_bridge.connect", icon="PLAY")

        if S.log:
            box = lay.box()
            box.label(text="Recent activity")
            col = box.column(align=True)
            for e in reversed(S.log[-6:]):
                icon = "ERROR" if not e["ok"] else ("VIEWZOOM" if e.get("query") else "CHECKMARK")
                col.label(text=f"{e['time']}  {e['title']}", icon=icon)

        if S.last_code:
            box = lay.box()
            box.label(text=f"Last code: {S.last_title}", icon="SCRIPT")
            col = box.column(align=True)
            lines = S.last_code.splitlines()
            for line in lines[:12]:
                col.label(text=line.replace("\t", "    ") or " ")
            if len(lines) > 12:
                col.label(text=f"... {len(lines) - 12} more lines")
            box.operator("blender_bridge.show_code", icon="TEXT")


CLASSES = (BRIDGE_OT_connect, BRIDGE_OT_disconnect, BRIDGE_OT_show_code, BRIDGE_PT_panel)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    atexit.register(_remove_connection_file)  # Blender closed while connected


def unregister():
    stop()
    atexit.unregister(_remove_connection_file)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
