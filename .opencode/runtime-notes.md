# opencode runtime notes

The workflow specs under `.claude/` were written for Claude Code. You are running
**opencode**, which is Claude Code-compatible for skills and rules but uses different
tool names. Apply the mapping below whenever a spec names a Claude Code tool.

## Tool name mapping (spec → opencode)

| Spec says | Use here |
|---|---|
| `WebFetch` | `webfetch` |
| `WebSearch` | `websearch` |
| `AskUserQuestion` | `question` |
| `Agent tool`, spawn a `general-purpose` agent | `task` tool with agent `general` |
| `Read` / `Edit` / `Write` / `Glob` / `Grep` / `Bash` | `read` / `edit` / `write` / `glob` / `grep` / `bash` |
| `Skill(name)` permission gates | skills load via the `skill` tool |

## Command wiring

- This repo's slash commands live in `.claude/commands/*.md` (the canonical specs).
  Matching thin-pointer shims in `.opencode/commands/*.md` load them; when a spec
  references `$ARGUMENTS`, it means the arguments passed to the `/command` here.
- `/scrape` and `/upskill` are skills, not command files: they load via the
  `skill` tool under the names `scrape` (from `.claude/skills/job-scraper/`) and
  `upskill`.

## Headless runs (dashboard)

When invoked via headless `opencode run` (e.g. from the local dashboard), the
`question` tool does not exist. Where a spec says "ask the user", write the
question as the final message and end the turn instead of calling a tool — the
dashboard relays the user's reply by continuing the session (`run -s`). Never
block waiting for input that cannot arrive.

## Web access and robots.txt

Specs mention that Claude Code's `WebFetch` identifies as `Claude-User` and honors
`robots.txt`. opencode's `webfetch` identifies differently, but the rule stands:
respect `Disallow` for `*` (and retry with browser headers via curl on 403, as
`09-web-research.md` describes).

## MCP-dependent commands

- `/notion-sync` expects Notion MCP tools (`mcp__notion__*`). Add the server to
  `opencode.json` (`"mcp": { "notion": { "type": "remote", "url": "https://mcp.notion.com/mcp" } }`)
  and authenticate before using it; the `claude mcp add` instructions in the spec
  do not apply here (use `/mcp` or the config).
- `/gmail-sync` expects Claude's Gmail connector (`mcp__claude_ai_Gmail__*`), which
  does not exist in opencode. It only works after installing a Gmail MCP server;
  without one, tell the user and skip the command.
