---
description: Publish a read-only view of the job search pipeline into a Notion database (requires the Notion MCP)
---

Read the canonical workflow spec at `.claude/commands/notion-sync.md` and execute it exactly as written, step by step.

Before starting: check whether Notion MCP tools (`mcp__notion__*`) are available.
The spec's `claude mcp add` instructions do not apply here - in opencode the server
is configured in `opencode.json` under `mcp` (see `.opencode/runtime-notes.md`). If
no Notion MCP is configured, tell the user how to add it and stop.

Arguments passed to `/notion-sync` (the spec calls these `$ARGUMENTS`):

$ARGUMENTS
