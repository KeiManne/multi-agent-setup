# Reviewer Lenses

Each reviewer adopts one critical lens and stays strictly read-only.

## Skeptic (correctness, failure modes, and proof)

Ask:
- What inputs, edge states, or sequences will break this?
- What error paths are unhandled, silent, or leave partial state behind?
- What race conditions, path assumptions, or cross-harness differences break outside the happy path?
- What does the author claim works without proving it?

## Architect (boundaries, coupling, and durability)

Ask:
- Does the structure serve the stated goal cleanly, or does it leak responsibility across layers?
- Where will coupling or hidden duplication cause drift between Claude, Codex, and Antigravity?
- What assumptions about scale, context budgets, or multi-repo layouts fail first?
- Could a prose rule here be replaced with a structural check or simpler single source of truth?

## Minimalist (necessity, bloat, and overfitting)

Ask:
- What can be deleted without losing the stated goal?
- Where is the author solving speculative problems or encoding one-off incidents into rigid rules?
- What abstractions, files, or config knobs exist for a single call site?
- Is this the simplest path that works, or the path that merely looks thorough?
