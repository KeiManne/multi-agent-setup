---
name: adversarial-review
description: Cross-model-family adversarial review using T3 Code delegate_task (Claude, Codex, Antigravity) across Skeptic, Architect, and Minimalist lenses with Lead Judgment. Triggers on "adversarial review", "cross-model review", or "challenge this design".
---

# Adversarial Review

Challenge code changes, architecture specs, or system updates using read-only reviewers on an **opposing model family** so blind spots from your own model get caught. Return a synthesized verdict with Lead Judgment; do not edit files during the review itself.

## Step 1. State scope and intent

Before spawning reviewers, write two lines:
- **Scope:** exact file paths, git branch/diff range, or spec files to review.
- **Intent:** what the change is trying to achieve. Reviewers test whether the work achieves the intent cleanly, without silently inventing a different goal.

Choose reviewer count by change size (any condition in a higher tier promotes the tier):

| Size | Rule | Lenses |
|---|---|---|
| Small | At most 50 changed lines AND at most 2 files | 1 (Skeptic) |
| Medium | 51 to 200 changed lines OR 3 to 5 files | 2 (Skeptic + Architect) |
| Large | Over 200 changed lines, over 5 files, OR any architecture/system design | 3 (Skeptic + Architect + Minimalist) |

Read `references/lenses.md` for the exact prompt focus of each lens.

## Step 2. Pick an opposing model family and enforce read-only

In T3 Code, call `orchestrator_capabilities` once per thread if not already called, then spawn reviewers with `delegate_task` on a **different model family** (Claude vs GPT/Codex vs Gemini, not merely a different provider that runs the same model family):
- If you are Gemini (Antigravity) or GPT (Codex), delegate to Claude (`claudeAgent`).
- If you are Claude, delegate to GPT (`codex`) or Gemini (`antigravity` on a Gemini model).
- Never silently switch away from a provider or model the user named; if unavailable, report it and stop.
- Outside T3 Code (where `delegate_task` is absent), fall back to explicit read-only CLI calls: `codex exec -s read-only - < brief.md` or `claude -p --permission-mode plan`.

Because T3 Code delegates inherit the parent thread's runtime mode (including `full-access`), capture `git status --short` in touched repos before launching reviewers and verify it is unchanged after they finish. Give every reviewer:
1. The stated intent and exact file paths or diff command to inspect.
2. Their assigned lens from `references/lenses.md`.
3. A strict read-only rule: inspect files and git diffs only, make zero edits, and cite exact `file:line` evidence for every finding.

## Step 3. Synthesize and apply Lead Judgment

Wait for all reviewers to return (do not poll in a loop; if a reviewer fails or times out, report it explicitly rather than skipping silently).

1. Confirm `git status --short` did not change during the read-only review.
2. Deduplicate overlapping findings and rank them `high`, `medium`, or `low`.
3. Verify every high-severity claim against the actual files before accepting it.
4. Write a **Lead Judgment** section stating, for each finding, whether you **Accept** or **Reject** it and why in one sentence. Explicitly reject false positives, style nits dressed up as defects, and over-engineering suggestions.

## Verdict format

- **PASS:** zero accepted high-severity findings.
- **CONTESTED:** high-severity findings exist where reviewers disagree, or where Lead Judgment rejects a reviewer's high finding pending the user's call.
- **REJECT:** one or more accepted high-severity findings must be fixed before proceeding.

```text
## Intent
<one-line statement of the goal>

## Verdict: PASS | CONTESTED | REJECT
<one-line summary>

## Findings
1. **[high|medium|low]** <finding with file:line reference>
   - Lens: Skeptic | Architect | Minimalist
   - Fix: <concrete change>

## Lead Judgment
- Finding 1: Accept | Reject: <one-line rationale>
```
