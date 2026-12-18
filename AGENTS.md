# Multi-Agent Setup: Agent & Technical Reference

If a user asked you to set up their shared multi-agent environment from this repository, read and follow [SETUP.md](SETUP.md) and [T3-CONFIG.md](T3-CONFIG.md) in order.

> **Scope guardrail:** Stay strictly within the core setup. Treat `optional/` and the standalone [KeiManne/second-brain](https://github.com/KeiManne/second-brain) repo as strictly opt-in extras: mention `second-brain` only as an optional item in Step 2 of `SETUP.md`, and never install either unless the user explicitly opts in.

## Architecture (`~/.agents/`)

```text
  T3 Code / Claude Code / Codex / Antigravity
          │              │               │
          ▼              ▼               ▼
  ~/.agents/AGENTS.md ◄── symlink (~/.claude/CLAUDE.md)
                      ◄── symlink (~/.codex/AGENTS.md)
                      ◄── Antigravity plugin rule (~/.gemini/config/plugins/multi-agent/rules/AGENTS.md)
          │
          ├── ~/.agents/skills/                 (symlinked to ~/.claude/skills/ + Antigravity skills.json)
          ├── ~/.agents/mcp/session_handoff.py  (one read-on-demand MCP for live sessions + context search)
          ├── ~/.agents/memory/                 (HOW TO BEHAVE: tight rules & traps, capped at 60 lines / 4 KB)
          │     ├── INDEX.md                    (one-line map of all operational notes)
          │     ├── HANDOFF.md                  (explicitly pinned active next steps)
          │     ├── machine.md                  (local machine, git, and tool quirks)
          │     └── preferences.md              (reusable working and formatting rules)
          ├── ~/.agents/context/                (WHAT TO KNOW: plain Markdown notes, or point at any notes dir)
          │     ├── INDEX.md                    (map of background context)
          │     ├── about.md                    (role, team, current priorities)
          │     ├── decisions.md                (settled technical/product calls and why)
          │     └── projects/                   (one living brief per active project)
          └── <repo>/AGENTS.md                  (repo invariants, plus CLAUDE.md containing @AGENTS.md)
```

## Components and harness wiring

- **Canonical global instructions (`~/.agents/AGENTS.md`):** Claude Code reads it via a symlink at `~/.claude/CLAUDE.md`, Codex reads it via a symlink at `~/.codex/AGENTS.md`, and Antigravity loads it via a plugin at `~/.gemini/config/plugins/multi-agent/` (`plugin.json` + `rules/AGENTS.md`). If `~/.claude/CLAUDE.md` already exists, `scripts/setup.py` backs it up and migrates it into `~/.agents/AGENTS.md` (or preserves an existing dotfiles symlink). Managed blocks use `<!-- multi-agent:start -->` and `<!-- multi-agent:end -->` markers.
- **Shared skills (`~/.agents/skills/`):** Installed once and symlinked into `~/.claude/skills/`, which Antigravity also reads through `~/.gemini/config/skills.json`. Ships with `reflect` (five-tier routing ladder plus an anti-overfitting gate), `meditate` (`audit.py` plus pruning), and optional `adversarial-review` (read-only cross-model review via T3 Code `delegate_task` across Skeptic, Architect, and Minimalist lenses with Lead Judgment).
- **Read-on-demand MCP (`~/.agents/mcp/session_handoff.py`):** Exposes live cross-harness session lookup (`session_find`, `session_recent`, `session_read`, `handoff_save` across T3 Code, Claude Code, Codex, and Antigravity) and on-demand context lookup (`context_search`, `context_read`). Works over stdio MCP and directly from the CLI (`--recent`, `--find`, `--read`, `--context-search`, `--context-read`). Zero background daemons.
- **Operational memory (`~/.agents/memory/`):** Local git repository for tight working rules, deploy traps, and preferences, capped at 60 lines and 4,096 bytes per file. Pass `--disable-claude-automemory` during setup to set `"autoMemoryEnabled": false` in `~/.claude/settings.json` so durable rules do not get stranded in Claude-only project folders.
- **Background context (`~/.agents/context/`):** Plain Markdown notes (who the user is, active project briefs, settled decisions) kept separate from operational rules and read on demand via `context_search` and `context_read`. Pass `--context-dir ~/path/to/notes` to point `~/.agents/context.json` at an existing Markdown folder or Obsidian vault without duplicating files.
- **T3 Code configuration:** Follow [T3-CONFIG.md](T3-CONFIG.md) and [templates/t3-settings.example.json](templates/t3-settings.example.json). Inside T3 Code, pass `--skip-t3-mcp` to `setup.py` and use T3's built-in tools (`t3_mcp_server_update`, `t3_project_create`, `t3_project_update`, `schedule_task`). Outside T3 Code (from Claude Code or Codex), drive the T3 UI with computer use where available (pausing for any sign-ins or OAuth prompts), or run `setup.py --apply --apply-t3-defaults` while T3 is closed.

## Privacy and redaction mechanics

- **Cross-project lookup:** `session-handoff` lets an agent in any repo search and read recent sessions across other workspaces so switching projects or apps works without saving first. Pass `--no-session-handoff` during setup to opt out.
- **Automatic exclusions:** Any session whose workspace path contains a `Private` path segment (case-insensitive, excluding macOS `/private/tmp`, `/private/var`, and `/private/etc`) or `/tmp/claude-` is skipped silently. Active code folders should not be named `private` if they need to remain discoverable.
- **Redaction:** Common API keys, tokens, passwords, URL credentials, and PEM private keys are redacted in linear time before any text leaves the MCP server or CLI.

## Manual CLI commands

```sh
python3 scripts/setup.py --inspect
python3 scripts/setup.py --dry-run
python3 scripts/setup.py --apply --disable-claude-automemory --apply-t3-defaults
python3 ~/.agents/mcp/session_handoff.py --recent
python3 ~/.agents/mcp/session_handoff.py --context-search
python3 ~/.agents/skills/meditate/scripts/audit.py --strict
```

Run the test suite with:

```sh
python3 -m unittest discover -s tests -v
```

## Repository invariants (when editing this repo)

- Keep everything zero-dependency (Python 3 standard library + plain Markdown).
- Never hardcode personal usernames, private company secrets, or external vault dependencies.
- Keep everything inside `optional/` strictly opt-in and isolated from the core setup.
- Run `python3 -m unittest discover -s tests -v` after any script change.
