---
name: meditate
description: Audit and prune shared agent memory, instructions, skills, and tooling to remove stale, duplicate, contradictory, or overfitting rules across Claude, Codex, and Antigravity. Triggers on "meditate", "audit memory", "prune skills", or "clean up agent memory".
---

# Meditate

Keep your multi-agent setup lean, consistent, and free of overfitting. Run periodically after several `reflect` cycles, when agents repeat stale rules, or when skills get dropped by harness context budgets.

**Quality bar:** a rule, memory note, or installed skill earns its place only if an agent would reliably get something wrong without it AND the topic is recurring or high-impact. Everything else is noise that degrades performance through context bloat and overfitting.

## Process

### 1. Run the deterministic inventory first
Run the read-only audit script before reading files by hand:

```sh
python3 ~/.agents/skills/meditate/scripts/audit.py
```

This reports:
- `~/.agents/memory/` file counts, size violations (hard cap: 60 lines or 4,096 bytes), unindexed orphans, broken index links, and dangling symlinks
- `~/.agents/context/` (or custom folder in `~/.agents/context.json`) health and dangling symlinks (no 60-line cap; reference knowledge is read on demand)
- Stray harness-private memories (`~/.claude/projects/*/memory/`, `~/.codex/memories_*.sqlite`), whether Claude `autoMemoryEnabled` is off, and stray home-root files (`~/AGENTS.md`, `~/CLAUDE.md`)
- Skill parity and broken symlinks across `~/.claude/skills/` (Claude + Antigravity) and `~/.agents/skills/` (Codex)
- Total YAML frontmatter byte budget across installed skills, flagging when the pool exceeds 50 KB and listing the heaviest descriptions
- Global instruction size (`~/.agents/AGENTS.md` or legacy `~/.claude/CLAUDE.md`) and Claude/Codex/Antigravity wiring status

### 2. Inspect for the five harms
Read `~/.agents/memory/`, `~/.agents/AGENTS.md` (or `~/.claude/CLAUDE.md`), active workspace `AGENTS.md` files, and check `~/.agents/context/` for stale or finished project briefs. For deeper audits, spawn a read-only opposing-model-family reviewer via T3 `delegate_task`. Flag items across five categories:

1. **Overfitting:** a one-off session tweak elevated into a rigid global rule, or a giant single-project plan dump sitting in memory and biasing unrelated tasks.
2. **Contradictions:** two rules or memories giving opposite instructions (for example, conflicting merge policies or tool preferences).
3. **Stale or superseded content:** rules referencing completed projects, old tool versions, or replaced workflows.
4. **Duplicates:** rules already enforced by code, tests, linters, skills, or `~/.agents/AGENTS.md` that still linger in memory notes.
5. **Budget hogs and dead tooling:** bloated skill descriptions causing harness eviction, unused skill packs, broken symlinks, or inactive scripts.

### 3. Check for structural promotions
For any prose rule that has been restated across files or corrected more than once, ask whether it should become a test, validator check, config flag, or script instead. If yes, replace the prose rule with the check.

### 4. Apply safe cleanups and stage risky cuts
- **Always back up outside `~/.agents/memory/` first:** copy removed files to `~/.agents/memory-archive/<YYYY-MM-DD>/` with `chmod 700`, preserving relative paths and verifying file hashes before clearing originals. Never store archives inside `~/.agents/memory/` where grep could hit them.
- **Apply directly when unambiguous:** fix broken symlinks, delete confirmed duplicates of canonical docs/skills, condense verbose notes under 50 lines (and under 4,096 bytes), remove finished `HANDOFF.md` items, and update `~/.agents/memory/INDEX.md`.
- **Ask the user first (one tight table) for high-impact cuts:** removing installed skill packs, changing shared team repo `AGENTS.md` files, resolving genuinely ambiguous contradictions, or deleting notes with unclear ownership.

### 5. Re-run the audit script to verify
Run `python3 ~/.agents/skills/meditate/scripts/audit.py` again, commit any `~/.agents/memory/` edits to its local git repo, and report before/after metrics.

## Output summary

```text
## Meditate Summary
- Memory pruned: [N deleted/archived, M condensed, K merged]
- Contradictions resolved: [list]
- Structural promotions: [prose rules replaced with checks/config]
- Skill budget: [before bytes -> after bytes, parity fixes]
- Needs user call: [optional table of high-impact cuts awaiting approval]
```
