# Module 3: Automated Searchable-Only Feeds

> **Opt-in module.** Only apply when explicitly requested. Useful once you have Module 1 + Module 2 and want everyday inputs (dictations, archived chats, messages, bookmarks) searchable without cluttering your curated wiki.

## The golden rule for feeds: searchable, not wiki evidence

High-volume automated captures (voice dictations, coding transcripts, chat logs) have very different signal-to-noise from notes you wrote deliberately. Keep them in dedicated folders that are **indexed for explicit search** (`scope="sessions"` or `scope="feeds"`), and **never compiled into `Wiki/`** unless you deliberately promote a specific takeaway into `Notes/` or `Inbox/`.

## Example feed pipelines

| Feed | Source | Destination | Handling rule |
|---|---|---|---|
| Voice dictations | Local dictation tool (for example Wispr Flow) | `Voice/` (one note per completed day) + meeting summaries to `Meetings/` | Verbatim dictations stay outside `Wiki/`; meeting summaries can feed `Wiki/` decisions and action items |
| Archived coding sessions & AI chats | Idle Claude Code, Codex, Antigravity transcripts (> 24 h idle) and exported chat archives | `Sessions/` | Keep human prompts + assistant replies only (drop tool noise/reasoning), strip harness wrappers, redact secrets, exclude `Private/` workspaces |
| Messaging | Local multi-network bridge (for example Beeper Desktop via read-only local token) | `Messages/` (one note per chat per completed week) | Configurable network exclusions (for example skip noisy work Slack channels), redact secrets, never route through `Inbox/` |
| Visual / link bookmarks | Bookmarking tool (for example Cosmos) | `Inbox/` -> `Sources/` (grouped by collection) | Save images or stills under `Attachments/`; follow standard source wiring |

## Safe ingestion mechanics

- **Idempotent state tracking:** Each feed keeps a small JSON cursor/config so re-runs only pull completed days or weeks without duplicating older entries.
- **Fault isolation:** Run feeds in sequence and record failures individually so one offline desktop app never blocks the rest of the pipeline.
- **Human-edit protection:** Record a byte hash for every generated feed file. Before committing a feed batch, verify no file was hand-edited; leave any human-edited feed note unstaged for manual review.
- **Secret redaction before write:** Run the same linear-time secret redactor on every feed note before it ever touches disk or git.
