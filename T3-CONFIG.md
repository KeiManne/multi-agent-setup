# T3 Code Settings & Project Layout

If [T3 Code](https://t3.codes) is your primary harness, a handful of settings and project-structure habits turn it into a clean control plane over Claude, Codex, and Antigravity.

See [templates/t3-settings.example.json](templates/t3-settings.example.json) for a complete sanitized reference matching `~/.t3/userdata/settings.json`.

## 1. Recommended global settings

Apply the safe, non-destructive defaults automatically with:

```sh
python3 scripts/setup.py --apply --apply-t3-defaults
```

(Only fills in keys that are not already set in `~/.t3/userdata/settings.json`, backs up the file first, and preserves `600` permissions. Close T3 Code briefly before writing `settings.json` from outside T3, or pass `--skip-t3-mcp` inside T3 and configure settings via computer use / T3 UI so a running app does not overwrite the file.)

| Setting | Recommended value | Why |
|---|---|---|
| `mcpGatewayEnabled` | `true` | **Settings > Labs > MCP gateway.** Add remote MCP servers (Notion, Linear, Vercel, Supabase, Slack, and so on) once under **Settings > Tools** and T3 shares them automatically across Claude, Codex, and Antigravity. |
| `defaultRuntimeMode` | `"auto"` | Lets agents read, edit, and run tests smoothly without blocking on every single command, while keeping safety boundaries intact. |
| `idleCompaction` | `"onReturn"` | Automatically compacts stale context when you return to an idle thread so long-lived threads stay crisp instead of hitting context limits. |
| `sidebarAutoSettleOnMerge` | `false` | Keeps merged threads visible in the sidebar until you intentionally archive or settle them. |
| `providerInstances.*.usageAccess` | `"allowed"` | Enables live usage/quota visibility across `claudeAgent`, `codex`, and `antigravity`. |
| `enableDeviceSupport` / `enableAgentDeviceAccess` | `true` (mobile devs only) | Optional: lets agents drive iOS Simulator or Android Emulator in T3's Device panel. |

### Favorite models (one per model family)

Pin one favourite model from each of the three providers in `favorites` (one Claude, one Codex/GPT, one Antigravity/Gemini). That makes one-click switching and cross-model-family adversarial review (`adversarial-review` skill) effortless.

## 2. How to organise T3 Projects

Instead of opening 20 tiny single-repo projects, group workspaces by **mode of work**:

| Project type | Example folder | `defaultThreadEnvMode` | Why |
|---|---|---|---|
| **Multi-repo work / company workspace** | `~/Documents/Work` (contains multiple git repos + docs) | `"local"` | Lets one thread span related repos, specs, and dashboards together. Put one short `AGENTS.md` + `CLAUDE.md` (`@AGENTS.md`) at this parent folder and add a pointer line to it in `~/.agents/AGENTS.md` so Codex sees it even inside child repos. |
| **Dedicated shipping app repo** | `~/Documents/Work/main-app` | `"worktree"` | Each new thread gets an isolated git worktree automatically, so 2 to 4 parallel agents can build features and PRs simultaneously without colliding on branches. |
| **Personal / side projects** | `~/Documents/Personal` | `"local"` | Keeps experiments, writing, and personal scripts separate from work context. |
| **Knowledge / notes vault (optional)** | `~/Documents/Notes` | `"local"` | Dedicated project if you keep a larger Markdown vault or Obsidian brain. |

## 3. Per-project verification scripts

Attach 1 to 2 fast, deterministic verification scripts to each active project under **Project Settings > Scripts** (`projectSettingsOverrides.<projectId>.defaultProjectScripts` in `settings.json`):

```json
{
  "id": "test",
  "name": "Test app",
  "command": "npm test",
  "icon": "test",
  "runOnWorktreeCreate": false
}
```

Good defaults: unit test command (`npm test`, `python3 -m unittest`) and typecheck/lint command (`npm run typecheck`). Keeping `runOnWorktreeCreate: false` keeps new worktree launches instant while making checks one click away.

## 4. Shared MCP servers in T3 Code

- **Local stdio MCP (`session-handoff`):** installed to `~/.agents/mcp/session_handoff.py` by `setup.py` (or registered inside T3 via `t3_mcp_server_update`). Powers both `"continue X"` cross-harness session lookup and `context_search` / `context_read`.
- **Remote HTTP MCPs:** add them once under **Settings > Tools** (`transport.type: "http"`), sign in via OAuth there, and keep `mcpGatewayEnabled: true`. Never copy OAuth tokens or secrets into dotfiles or git.

## 5. Weekly self-learning scheduled task (optional)

Set up one recurring weekly T3 scheduled task (for example Sunday evening, `freshSession: true`) on your preferred reasoning model that:
1. Runs `python3 ~/.agents/skills/meditate/scripts/audit.py`.
2. Scans the past 7 days of sessions via `session_recent` / `session_read`.
3. Runs `reflect` (routing recurring traps/decisions) and `meditate` (pruning stale or overfitting rules), commits `~/.agents/memory/` locally, and never pushes git remotes unattended.
