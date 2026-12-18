# Agent Setup Protocol

When a user points you at this repository and asks you to set up their multi-agent environment, follow these four steps in order. Never overwrite existing user configs or delete existing memories without backing them up and showing the dry run first.

> **Scope guardrail:** Stay strictly within the core setup below. Do **not** install anything inside `optional/` or clone the standalone [second-brain](https://github.com/KeiManne/second-brain) repo unless the user explicitly opts in during Step 2 question 5.

## Step 1. Inspect the machine (read-only)

Run the read-only inspector first so you ask only relevant questions:

```sh
python3 scripts/setup.py --inspect
```

Note from the output:
- Which harnesses are already present (`T3 Code`, `Claude Code`, `Codex`, `Antigravity`)
- Whether `~/.agents/AGENTS.md` or `~/.claude/CLAUDE.md` already exists (and how big it is)
- Whether any `~/.claude/projects/*/memory/` files or a stray `~/AGENTS.md` already exist
- Whether `~/.agents/memory/`, `~/.agents/context/`, `~/.agents/skills/`, or `session-handoff` MCP are already set up

## Step 2. Interview the user (short, one or two questions at a time)

Keep the interview fast (at most 5 questions total; skip any already answered by `--inspect`):

1. **Harnesses:** Confirm which tools they use (T3 Code, Claude Code, Codex, Antigravity) so we wire only what they have.
2. **Main workspaces and context folder:** Ask which project folders or repos they work in most, and whether they want to use the lightweight built-in `~/.agents/context/` folder (for `about.md`, `decisions.md`, and `projects/`) or point `context_search` / `context_read` at an existing Markdown notes folder they already maintain (`--context-dir <path>`).
3. **Standing rules:** Ask for 2 to 5 rules they constantly repeat to agents (writing style, commit or PR habits, deploy warnings, coding conventions) to seed `~/.agents/memory/preferences.md` or `~/.agents/AGENTS.md`.
4. **Existing Claude auto-memory (only if `--inspect` found files):** Ask whether they want you to extract still-live rules into `~/.agents/memory/`, archive the old `~/.claude/projects/*/memory/` files safely to `~/.agents/memory-archive/<date>/` (mode `700`), and set `"autoMemoryEnabled": false` in `~/.claude/settings.json`.
5. **T3 Code & optional extras:** If they use (or want to set up) T3 Code, confirm whether they want:
   - the recommended T3 Code defaults, project layout (`local` for multi-repo parent workspaces vs `worktree` for active git apps), and per-project test/check scripts per [T3-CONFIG.md](T3-CONFIG.md) (configured via T3 tools or computer use),
   - the `adversarial-review` skill (cross-model-family review in T3 Code using `delegate_task`), and
   - a weekly T3 scheduled task to run `reflect` and `meditate` automatically, and
   - **optional standalone Second Brain:** mention once that if they want a full two-layer Obsidian vault with an AI-compiled wiki and read-only `brain` MCP later, it lives in its own repo at `https://github.com/KeiManne/second-brain` (strictly optional; skip unless they say yes now, in which case run its `SETUP.md` after Step 4 completes).

## Step 3. Preview and apply safely

1. Run a dry run first with the flags matching their answers and show the planned changes (`setup.py` wires Codex and Antigravity only when `~/.codex` or `~/.gemini` already exists, unless forced with `--codex` / `--antigravity` or skipped with `--no-codex` / `--no-antigravity`):

```sh
python3 scripts/setup.py --dry-run [--context-dir <path>|--no-context] [--apply-t3-defaults] [--include-adversarial-review] [--disable-claude-automemory] [--codex|--no-codex] [--antigravity|--no-antigravity] [--skip-t3-mcp]
```

> **Check for `replace (backup)` lines before applying:** if the dry run shows `replace (backup)` for an existing real `~/.codex/AGENTS.md` or `~/.claude/CLAUDE.md` file (or an existing skill), read its contents first and merge any still-live rules into `~/.agents/AGENTS.md` or `~/.agents/memory/` so nothing useful is lost when it becomes a symlink. (If `~/.claude/CLAUDE.md` exists and `~/.agents/AGENTS.md` does not yet, `setup.py` automatically migrates `~/.claude/CLAUDE.md` into `~/.agents/AGENTS.md` with a backup, or preserves an existing dotfiles symlink.)

> **Note on T3 Code (`settings.json` vs live UI):** when running **inside T3 Code**, pass `--skip-t3-mcp` (and omit `--apply-t3-defaults`), then register `session-handoff` using T3's `t3_mcp_server_update` tool (server name `session-handoff`, stdio command `/usr/bin/python3` or `python3`, args `["-B", "<home>/.agents/mcp/session_handoff.py"]`) so a running T3 app does not overwrite `settings.json`. When running from **Claude Code or Codex outside T3**, either quit T3 briefly before running `--apply-t3-defaults` or configure the T3 toggles in the T3 UI via computer use in Step 4.

2. Once they confirm (or immediately if they asked you to set it up with sensible defaults):

```sh
python3 scripts/setup.py --apply [--context-dir <path>|--no-context] [--apply-t3-defaults] [--include-adversarial-review] [--disable-claude-automemory] [--codex|--no-codex] [--antigravity|--no-antigravity] [--skip-t3-mcp]
```

What `setup.py --apply` guarantees:
- Validates existing JSON and Codex TOML files up front before modifying anything, and backs up every modified file to `~/.agents/backups/<timestamp>/` (mode `700`) while preserving file permissions (such as `600`) and dotfiles symlinks.
- Creates or updates the canonical `~/.agents/AGENTS.md` using idempotent `<!-- multi-agent:start -->` / `<!-- multi-agent:end -->` markers (migrating an existing `~/.claude/CLAUDE.md` with a backup, or preserving a dotfiles symlink), and symlinks `~/.claude/CLAUDE.md -> ~/.agents/AGENTS.md`.
- Links `~/.codex/AGENTS.md -> ~/.agents/AGENTS.md` and registers `session-handoff` in `~/.codex/config.toml` (when Codex is detected or enabled).
- Writes a clean Antigravity plugin at `~/.gemini/config/plugins/multi-agent/` (`plugin.json` + `rules/AGENTS.md` pointing to `~/.agents/AGENTS.md`), adds `~/.claude/skills` to `~/.gemini/config/skills.json`, and registers `session-handoff` in `~/.gemini/config/mcp_config.json` (when Antigravity is detected or enabled).
- Installs `~/.agents/mcp/session_handoff.py` (read-on-demand cross-harness session lookup plus `context_search` / `context_read`, with secret redaction).
- Installs `reflect` and `meditate` (plus `adversarial-review` if requested) into `~/.agents/skills/` and symlinks them into `~/.claude/skills/`.
- Creates starter files in `~/.agents/memory/` (`INDEX.md`, `HANDOFF.md`, `machine.md`, `preferences.md`) and `~/.agents/context/` (`INDEX.md`, `about.md`, `decisions.md`, `projects/README.md`) without overwriting existing notes (or writes `~/.agents/context.json` if `--context-dir` is given), and initializes local git repos for each starter folder.

3. Post-install steps:
   - If standalone Claude Code CLI is installed, run the exact `claude mcp add` command printed at the end of `setup.py --apply` (do not hand-edit `~/.claude.json`), for example:
     ```sh
     claude mcp add --scope user session-handoff -- /usr/bin/python3 -B "$HOME/.agents/mcp/session_handoff.py"
     ```
   - Fill in `~/.agents/memory/preferences.md` and `~/.agents/memory/machine.md` with operational rules gathered in Step 2 (keeping every operational file under 50 lines), and optionally seed `~/.agents/context/about.md` plus 1 or 2 project briefs in `~/.agents/context/projects/` if using the built-in context folder.
   - If they approved migrating and clearing old Claude auto-memory, archive every old file preserving relative project paths into `~/.agents/memory-archive/<YYYY-MM-DD>/` (mode `700`), verify SHA-256 hashes, then clear the archived originals.
   - If they have a parent workspace folder (for example `~/Documents/Work`) containing multiple git repos, offer to create a short `AGENTS.md` + `CLAUDE.md` (`@AGENTS.md`) there and add one pointer line in `~/.agents/AGENTS.md` so Codex reads it even inside child repos.
   - Commit the seeded files in `~/.agents/memory/` (and `~/.agents/context/` if created).

## Step 4. Configure T3 Code (UI / computer use) and verify

1. If they use T3 Code, configure their T3 workspace following [T3-CONFIG.md](T3-CONFIG.md) and [templates/t3-settings.example.json](templates/t3-settings.example.json):
   - **Best path (inside T3 Code once downloaded):** use T3's built-in tools directly (faster and more reliable than UI clicking):
     - `t3_mcp_server_update` to register `session-handoff` (and any remote HTTP MCP URLs they want)
     - `t3_project_create` and `t3_project_update` to register their main projects from Step 2, set `defaultThreadEnvMode` (`"local"` for multi-repo parent workspaces and notes folders; `"worktree"` for dedicated shipping git repos), and attach 1 to 2 fast `scripts` (`npm test`, `typecheck`, `unittest`) per project
     - `schedule_task` to create the optional weekly `reflect` + `meditate` schedule (`freshSession: true`)
     - Then have the user enable **Settings > Labs > MCP gateway** (if not already set), sign in to providers (Claude, Codex, Antigravity), and complete any OAuth prompts under **Settings > Tools**.
   - **From Claude Code or Codex outside T3:** if your harness has a computer-use / desktop-control tool available, launch T3 Code and drive its UI to add projects, attach scripts, toggle **Settings > Labs > MCP gateway**, and enable providers, **pausing for the user to complete any OAuth or provider sign-in directly in the UI** (never ask for passwords or tokens in chat). If running in a plain terminal CLI without computer use, run `setup.py --apply --apply-t3-defaults` while T3 is closed to write global defaults + `session-handoff`, then give the user the short remaining UI checklist (or have them paste the prompt once inside T3 Code to auto-create their projects via `t3_project_create`).

2. Run all three verification checks and confirm your new wiring is green (if `audit.py --strict` flags pre-existing skill drift or old private memories you were not asked to touch, report them to the user rather than moving their existing files unasked):

```sh
python3 ~/.agents/skills/meditate/scripts/audit.py --strict
python3 ~/.agents/mcp/session_handoff.py --recent --limit 5
python3 ~/.agents/mcp/session_handoff.py --context-search
```

3. Hand over with one quick smoke test: have them start a fresh thread (or restart already-open Claude threads) and try `"continue <recent project>"` to confirm automatic cross-harness pickup end to end.
