# Multi-Agent Setup

![Shared context across every agent](assets/cover.png)

A minimal, file-based setup for running Claude, Codex, and Antigravity (especially inside [T3 Code](https://t3.codes)) with shared instructions, shared skills, shared operational memory, a lightweight local context folder, and automatic cross-harness session pickup ("continue X" from any thread or app without saving first). Zero background daemons and zero external dependencies.

## Quick start (let your agent set it up)

Once you have downloaded [T3 Code](https://t3.codes) (or from Claude Code / Codex with computer use enabled), paste this:

```text
Clone https://github.com/KeiManne/multi-agent-setup and follow SETUP.md to interview me and set up my shared multi-agent environment. Also configure my T3 Code settings, projects, and verification scripts per T3-CONFIG.md using T3's built-in tools (t3_project_create, t3_project_update, t3_mcp_server_update, schedule_task) or computer use where needed, pausing for any sign-ins.
```

Your agent will inspect what is already installed on your Mac, ask a few short questions, show a dry-run plan before changing anything, back up existing configs, wire up your harnesses and T3 Code workspace, and verify everything passes.

## How it works (three context layers, six primitives)

```text
  T3 Code / Claude Code / Codex / Antigravity
          │              │               │
          ▼              ▼               ▼
  ~/.agents/AGENTS.md ◄── symlink (~/.claude/CLAUDE.md)
                      ◄── symlink (~/.codex/AGENTS.md)
                      ◄── Antigravity plugin rule (~/.gemini/config/plugins/multi-agent/rules/AGENTS.md)
          │
          ├── ~/.agents/skills/              (symlinked to ~/.claude/skills/ + Antigravity skills.json)
          ├── ~/.agents/mcp/session_handoff.py  (one read-on-demand MCP for live sessions + context search)
          ├── ~/.agents/memory/              (HOW TO BEHAVE: tight rules & traps, capped at 60 lines / 4 KB)
          │     ├── INDEX.md                 (one-line map of all operational notes)
          │     ├── HANDOFF.md               (explicitly pinned active next steps)
          │     ├── machine.md               (local machine, git, and tool quirks)
          │     └── preferences.md           (reusable working and formatting rules)
          ├── ~/.agents/context/             (WHAT TO KNOW: plain Markdown 2nd brain, or point at any notes dir)
          │     ├── INDEX.md                 (map of background context)
          │     ├── about.md                 (role, team, current priorities)
          │     ├── decisions.md             (settled technical/product calls and why)
          │     └── projects/                (one living brief per active project)
          └── <repo>/AGENTS.md               (repo invariants, plus CLAUDE.md containing @AGENTS.md)
```

1. **One canonical global instructions file (`~/.agents/AGENTS.md`).** Everything shared lives under `~/.agents/`. Claude Code reads `~/.agents/AGENTS.md` through a symlink at `~/.claude/CLAUDE.md`, Codex reads it through `~/.codex/AGENTS.md`, and Antigravity loads it through a dedicated plugin at `~/.gemini/config/plugins/multi-agent/`. Edit one file and every agent updates together. (If you already have a `~/.claude/CLAUDE.md`, `setup.py` backs it up and migrates it cleanly, or preserves existing dotfiles symlinks.)
2. **One shared skills folder (`~/.agents/skills/`).** Skills live once and symlink into `~/.claude/skills/`, which Antigravity also reads via `~/.gemini/config/skills.json`.
3. **One read-on-demand MCP (`~/.agents/mcp/session_handoff.py`).** Handles both **live session pickup** (`session_find`, `session_recent`, `session_read`, `handoff_save` across T3 Code, Claude Code, Codex, and Antigravity) and **on-demand context lookup** (`context_search`, `context_read` over your local context folder), with automatic secret redaction and zero background timers. Also works directly from the CLI (`--recent`, `--find`, `--read`, `--context-search`, `--context-read`).
4. **One tight operational memory folder (`~/.agents/memory/`).** Rules, deploy traps, and preferences tracked in a local git repo, capped at 60 lines and 4,096 bytes per file so context stays sharp. Pass `--disable-claude-automemory` (recommended during setup) to set `"autoMemoryEnabled": false` in `~/.claude/settings.json` so durable rules stop getting trapped where Codex and Antigravity cannot see them.
5. **One lightweight shared context folder (`~/.agents/context/`).** Plain Markdown reference knowledge (who you are, active project briefs, settled decisions) kept separate from tight operational rules and loaded only on demand via `context_search` and `context_read`. Already have a Markdown notes folder or Obsidian vault? Pass `--context-dir ~/path/to/notes` to point at it via `~/.agents/context.json` without duplicating anything.
6. **Two upkeep skills (`reflect` and `meditate`), plus optional `adversarial-review`.**
   - `reflect`: captures real corrections and gotchas after a session and routes them down a five-tier priority ladder (structural check first, then skill, repo `AGENTS.md`, `~/.agents/memory/` for tight rules, `~/.agents/context/` for settled decisions/project briefs, or `HANDOFF.md`) behind an anti-overfitting gate.
   - `meditate`: runs a deterministic audit script (`audit.py`) and prunes stale, duplicate, contradictory, or overfitting rules and bloated skill descriptions.
   - `adversarial-review` (optional): runs a read-only cross-model-family review (Claude vs GPT vs Gemini) via T3 Code `delegate_task` across Skeptic, Architect, and Minimalist lenses with Lead Judgment.

## Optional advanced blueprints (`optional/`)

The core setup above is complete on its own and intentionally stays zero-dependency. If you later outgrow plain Markdown files and want a full Obsidian + LLM Wiki + local hybrid search (`qmd`) + read-only `brain` MCP + automated capture feeds setup, see the strictly opt-in, atomic blueprints in [optional/obsidian-brain/](optional/obsidian-brain/README.md) (inspired by [Andrej Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) and [Steph Ango's (kepano) Obsidian vault template](https://stephango.com/vault)). Agents following `SETUP.md` will never install anything from `optional/` unless you explicitly ask for a specific module.

## Privacy and scope

- **Cross-project by design:** `session-handoff` lets an agent in any repo search and read your recent sessions from other workspaces so switching projects or harnesses works without saving first. If you do not want cross-project session lookup, pass `--no-session-handoff` during setup.
- **Automatic exclusions and redaction:** any session whose workspace path contains a `Private` folder component (case-insensitive, excluding macOS `/private/tmp`, `/private/var`, `/private/etc`) or `/tmp/claude-` is skipped silently. Avoid naming active code folders `private` if you want them discoverable. Common API keys, tokens, passwords, URL credentials, and PEM private keys are redacted before text leaves the tool.

## T3 Code settings, projects, and remote MCPs

If T3 Code is your main harness, see [T3-CONFIG.md](T3-CONFIG.md) and the sanitized [templates/t3-settings.example.json](templates/t3-settings.example.json) for the full T3 Code setup:
- **Global defaults (`--apply-t3-defaults`):** turns on **Settings > Labs > MCP gateway** (`mcpGatewayEnabled: true`), `defaultRuntimeMode: "auto"`, `idleCompaction: "onReturn"`, and `sidebarAutoSettleOnMerge: false` without overwriting existing preferences.
- **Project topology:** multi-repo parent folders in `"local"` mode (with a shared parent `AGENTS.md`), dedicated shipping app repos in `"worktree"` mode for parallel threads, and 1 to 2 fast test/check scripts per project (`defaultProjectScripts`).
- **Remote MCP servers:** add Notion, Linear, Vercel, Supabase, Slack, and so on once under **Settings > Tools**, sign in there, and T3 shares them across Claude, Codex, and Antigravity automatically.

## Day-to-day usage

- Open a fresh thread in any harness and say `continue <topic>` to pick up earlier work automatically without having saved first.
- After a messy session, deploy trap, or explicit correction, say `reflect`.
- Every few weeks (or if agents start following stale rules), say `meditate` or run a weekly T3 scheduled task.
- Before shipping a big design or diff, say `adversarial review`.

## Manual CLI usage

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
