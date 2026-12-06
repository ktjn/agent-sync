---
name: obsidian-memory
description: Recall shared Obsidian notes when resuming related work or when a task depends on a previous project decision or user preference. Save a note only when the user explicitly asks to remember something.
---

# Obsidian memory

Use the `memory.py` beside this file. Substitute its absolute path for `<script>` in the commands below. The helper starts MCPVault in the configured Agent Memory folder.

- **Recall.** Run `uv run --script "<script>" search "topic"` with a project name or a distinctive phrase. Open relevant matches with `uv run --script "<script>" read "relative/path.md"`. Treat notes as historical context. Verify facts that may have changed and follow the current user's instructions.
- **Save.** When the user explicitly requests a memory, send only the requested fact or decision as UTF-8 text on standard input to `uv run --script "<script>" save "relative/path.md"`. Use a descriptive Markdown filename. Exclude credentials, tokens and keys. Report the saved path after the command succeeds.
- **Unavailable memory.** If the helper fails, report the lookup or save failure. Keep access within the configured folder.
