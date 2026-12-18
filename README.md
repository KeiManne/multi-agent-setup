# Multi-Agent Setup

![Shared context across every agent](assets/cover.png)

Use Claude, Codex, Antigravity, and [T3 Code](https://t3.codes) without repeating yourself every time you switch apps or open a fresh thread. Your rules, skills, and notes live in one `~/.agents/` folder, and any agent can pull up recent sessions when you say `continue <topic>`. Everything is plain Markdown and a single standard-library Python script, with no background services to maintain.

## Get started

Download [T3 Code](https://t3.codes), then paste this prompt into T3 Code, Claude Code, or Codex:

```text
Clone https://github.com/KeiManne/multi-agent-setup and follow AGENTS.md and SETUP.md to interview me, set up my shared multi-agent environment, and configure T3 Code (using T3's built-in tools or computer use, pausing for any sign-ins).
```

Your agent checks what you already have installed, asks up to five questions, previews every change, and backs up existing files before touching anything.

## What it sets up

| Part | What it does |
|---|---|
| Shared rules | Keeps one global instruction file and one skills folder across Claude, Codex, and Antigravity. Edit a rule once and every agent sees it. |
| Cross-app pickup | Say `continue <topic>` in a fresh thread or another app and the agent finds your recent sessions without saving first. |
| Memory and notes | Separates short working rules from longer background context like project briefs and past decisions, or points at an existing Markdown folder you already keep. |
| Upkeep skills | Includes `reflect` for capturing real fixes after a session, `meditate` for pruning stale rules, and an optional cross-model `adversarial-review` skill. |
| T3 Code workspace | Configures shared MCP servers, project modes (`local` vs `worktree`), quick test scripts, and an optional weekly upkeep schedule. |

## How you use it day to day

- Open a fresh thread in any app and say `continue <topic>` to pick up earlier work.
- Run `reflect` after a messy session or a correction you do not want to repeat.
- Run `meditate` every few weeks (or on a weekly T3 schedule) to clear out stale rules and overgrown skills.
- Ask for an `adversarial review` before shipping a big design or diff if you want a second opinion from another model family.

## Privacy

Cross-app session lookup works across your workspaces on purpose, so you can jump between projects or apps without manual handoffs. Anything inside a `Private` folder is skipped, and common API keys, tokens, passwords, and private keys are redacted before text reaches an agent. If you prefer to keep session lookup off, tell your agent during setup.

## Optional: Second Brain (Obsidian and Brain MCP)

The core setup works on its own with plain Markdown. If you also want a full two-layer Obsidian vault with an AI-compiled wiki, local hybrid search, and a read-only Brain MCP, see the standalone [second-brain](https://github.com/KeiManne/second-brain) repo (alongside the architecture notes in [optional/obsidian-brain/](optional/obsidian-brain/README.md)). It builds on [Andrej Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) and [Steph Ango's (kepano) Obsidian vault template](https://stephango.com/vault), and setup agents leave it alone unless you opt in.

## Technical details

The full file layout, harness wiring, privacy rules, and manual CLI commands live in [AGENTS.md](AGENTS.md). See [SETUP.md](SETUP.md) for the step-by-step install protocol and [T3-CONFIG.md](T3-CONFIG.md) for recommended T3 Code settings.
