# Changelog

## 0.1.0 - 2026-12-02

First public release.

- Blender add-on (Blender 4.2+): local-only bridge with per-session token, undo step per request,
  activity panel, viewport screenshots.
- MCP server with 13 tools: live scene control, screenshots, undo, asset search/info/download,
  pack browsing, one-call import of HDRIs, textures and models, animation playback.
- Asset sources: Poly Haven, ambientCG, Kenney and Quaternius (via their official OpenGameArt
  uploads), and optional Sketchfab with the user's own account.
- Import fixes learned the hard way: per-pack scale normalisation (`height`), Empty roots so
  FBX animations cannot undo placement, auto-fix of zero-alpha FBX materials, hidden bone shapes,
  looping of short animations with NLA strips.
- Claude Code plugin (MCP server + workflow skill) and `blender-bridge` CLI
  (`install-addon`, `sketchfab-login`, and every tool as a command).
