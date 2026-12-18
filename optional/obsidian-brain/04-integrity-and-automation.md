# Module 4: Deterministic Integrity Checks & Scheduled Processing

> **Opt-in module.** Only apply when explicitly requested. Turns an LLM-maintained vault from "works until an agent breaks a link or drops a paragraph" into a reliable long-term system.

## Never trust prose rules alone

Whenever an agent writes to a large vault, enforce invariants with deterministic scripts that fail loud before anything is committed or indexed:

1. **Body-hash immutability check:** Hash every source note body before and after wiring; abort if any human prose changed.
2. **Pre-write decision validation:** Validate frontmatter schema (`categories`, `created`, `source`, `description`), target folders, and link targets before touching files on disk.
3. **Shrinkage & sync-conflict guard:** Stop and ask the user if any note disappeared, became empty, lost more than 50% of its body, or shows a sync-conflict copy.
4. **Broken-link repair:** Resolve wikilinks that Obsidian cannot follow (for example links targeting an alias instead of a note title or path) automatically when unambiguous, and list ambiguous ones for the user.
5. **Page-split proof:** When splitting a long wiki page into a hub and facets, prove programmatically that every cited paragraph moved whole with zero dropped citations.
6. **Privacy boundary check:** Fail if any note tagged `sensitivity: private` sits outside `Private/`, and count files in `Private/` without printing their names or paths.
7. **Manifest & health report:** Generate a single `MANIFEST.md` metadata table and a local (gitignored) `Wiki/health.md` report. Gate search index refreshes (`qmd`) so the index only refreshes when every integrity check passes.

## Scheduled inbox processing

Once wiring, compiling, and integrity checks are scripted, you can automate upkeep on a light cadence (for example twice a week via a T3 Code scheduled task or local cron):

1. Pull completed feed items (Module 3) and commit them separately from manual captures.
2. Wire pending `Inbox/` captures and newly written `Daily/` notes into the source layer.
3. Compile touched `Wiki/` pages and reconcile any source notes edited since their last compile.
4. Run the full integrity validator; refresh the local search index only if all checks pass.
5. Leave anything marked `needs-review` or any shrinkage/conflict alert for a short human review pass, and never force-push remotes unattended.
