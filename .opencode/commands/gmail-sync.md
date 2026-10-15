---
description: Read Gmail for status signals on open applications (requires a Gmail MCP server)
---

Read the canonical workflow spec at `.claude/commands/gmail-sync.md` and execute it exactly as written, step by step.

Before starting: check whether Gmail MCP tools are available. The spec expects
Claude's Gmail connector (`mcp__claude_ai_Gmail__*`); here it only works if a Gmail
MCP server has been added to opencode. If none is available, tell the user and stop.

Arguments passed to `/gmail-sync` (the spec calls these `$ARGUMENTS`):

$ARGUMENTS
