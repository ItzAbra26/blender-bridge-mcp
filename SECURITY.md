# Security

Blender Bridge lets an AI assistant run Python inside your Blender session. That is powerful, so
the design keeps the attack surface small:

| Measure | Detail |
|---|---|
| Local only | The add-on binds to `127.0.0.1` on a random port. Nothing on your network can reach it. |
| Per-session token | A new 256-bit token is created on every **Connect** and checked in constant time. It is stored in `~/.blender_bridge/connection.json` (your user folder) and deleted on **Disconnect**. |
| Opt-in | The add-on never starts by itself; you click **Connect** each session. |
| No telemetry | No analytics, no internet access from inside Blender. Downloads happen in the MCP server, not in Blender. |
| Undo + transparency | Every request is one undo step (Ctrl+Z) and the panel shows the last code that ran. |
| Download consent | `download_asset` refuses to run until the assistant has shown you the files, size, source and license and you approved (`user_confirmed=true`). MCP clients also ask you before each tool call. |
| Safe extraction | Archives are extracted with path-traversal checks and size/file-count limits. Only images and model files are written - never `.blend` files (which can contain scripts) or executables. |
| Your own accounts | Sketchfab is optional and uses *your* token, stored locally and never printed. |

Still: any program running as your user can read your user folder. Only connect while you are
using it, and save your work first.

## Reporting a vulnerability

Please open a private security advisory on GitHub (Security → Report a vulnerability) rather than
a public issue.
