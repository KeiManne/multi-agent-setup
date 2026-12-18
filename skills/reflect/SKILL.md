---
name: reflect
description: Capture and route durable learnings after a session, correction, or gotcha across Claude, Codex, and Antigravity. Triggers on "reflect", "remember this", "capture learnings", or "save this lesson".
---

# Reflect

Review the finished session and persist high-signal learnings to the right shared layer, or encode them structurally so future sessions cannot repeat the mistake. Never silo durable cross-tool learnings in harness-private auto-memory.

## Process

1. **Read current state first.** Read `~/.agents/memory/INDEX.md` and, if inside a repo or workspace, its `AGENTS.md` (or `CLAUDE.md`) so you never duplicate or contradict an existing rule.
2. **Scan the session** for:
   - Mistakes made and explicit corrections from the user
   - Deploy, merge, build, or environment gotchas
   - Tool, CLI, or MCP quirks discovered
   - Friction in skill execution, orchestration, or delegation
   - Repeated manual steps that should be automated or encoded
3. **Run the anti-overfitting gate** on every candidate learning before writing anything. Keep an item only if it passes all three checks:
   - Would another agent reliably get this wrong without it?
   - Is this a recurring pattern or high-blast-radius trap, rather than a one-off task tweak?
   - Does it replace or contradict an existing rule? If yes, edit or delete the old rule instead of stacking a new one beside it.
4. **Route each surviving item** down the priority ladder below. Stop at the highest tier that fits.
5. **Update `~/.agents/memory/INDEX.md`** if any file in `~/.agents/memory/` was added, renamed, or deleted, and commit changes in `~/.agents/memory/` if it is a git repo.

## Routing ladder (highest priority first)

### 1. Structural enforcement
Ask first: can a test, lint rule, validator, config flag, or script guard prevent this failure without agent cooperation? If yes, implement the check (or note a concrete follow-up) and skip the prose note.

### 2. Shared skill file (`~/.agents/skills/<name>/SKILL.md`)
If the lesson changes how a skill works (process, output bar, edge cases, or triggers), update the skill directly. Keep YAML `description` frontmatter concise (under 300 bytes where possible) to avoid blowing harness context budgets.

### 3. Repo `AGENTS.md` (plus `CLAUDE.md` holding `@AGENTS.md`)
Codebase invariants, build/test commands, and repo-specific traps for repos you own. For shared team repos, do not leave personal machine quirks as uncommitted team diffs; route those to Tier 4 unless opening a PR.

### 4. Shared operational memory (`~/.agents/memory/`) vs reference context (`~/.agents/context/`)
Keep behavioural rules strictly separated from reference background knowledge:
- **Operational traps and rules (`~/.agents/memory/`):** local machine quirks, deploy/merge traps, MCP workarounds, and cross-project preferences. One topic per lowercase hyphenated file (`machine.md`, `preferences.md`, `repos.md`). Keep every file under 50 lines (hard ceiling 60 lines and 4,096 bytes). Bullets over prose, no session transcripts or multi-page plans.
- **Reference knowledge and settled decisions (`~/.agents/context/` or `~/.agents/context.json`):** durable project briefs (`projects/<name>.md`), architecture/product decisions (`decisions.md`), and role/team context (`about.md`). Loaded on demand via `context_search` / `context_read`, so it never bloats everyday operational memory.
- Never write durable cross-tool notes to `~/.claude/projects/*/memory/` or Codex's private memory store.

### 5. Working continuity (`~/.agents/memory/HANDOFF.md`)
Unfinished work, active branches, touched files, and the next step needed when switching agents or resuming within the next seven days. Delete completed entries. Never save secrets.

## Output summary

End with a compact summary listing only sections that changed:

```text
## Reflect Summary
- Structural: [checks, tests, or config guards added]
- Skills: [skill files updated]
- Repo AGENTS: [repo instruction files updated]
- Shared memory: [~/.agents/memory/ files created, updated, or pruned]
- Handoff: [HANDOFF.md entries updated or cleared]
- Skipped: [candidates dropped as one-offs, duplicates, or low-value]
```
