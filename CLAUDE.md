# CLAUDE.md

Read `AGENTS.md` first: it is the full manual for making a video with this repo (pipeline, script format,
Blender episode structure, review loop, rendering, assets, licenses). Then read `docs/blender-gotchas.md` before
writing any Blender code.

Claude Code specifics:

- You can read images: open every stills sheet, review sheet and contact sheet yourself with the Read tool, and
  open full-size frames when something is small. Do not hand over a video whose frames you have not looked at.
- Long renders: start `python -m studio.render_chunks ...` in the background and wait for it to finish; do not
  poll in a tight loop. Do not start another Blender process or a build while it runs.
- Write multi-line Python helper scripts to a temp file and run them (big shell heredocs break on Windows).
- Get the user's yes on the script before generating voice or rendering. Commit or push only when asked.
- Keep user-specific notes (their channel, decisions, progress) in `stories/<slug>/` or your memory, not in this
  file, so the repo stays generic.
