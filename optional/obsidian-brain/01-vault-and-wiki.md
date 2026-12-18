# Module 1: Immutable Source Layer + Disposable Wiki Layer

> **Opt-in module.** Only apply when explicitly requested. Requires no MCP server or search daemon; plain Markdown + Obsidian (or any editor) is enough.

## The two core invariants

Two rules make an LLM-maintained knowledge base trustworthy over years:

1. **Human prose is immutable.** Once you write a note, an agent may add YAML frontmatter (`categories`, `description`, `topics`, `links`, `created`, `source`) and move the note out of `Inbox/` once, but it must **never rewrite your body text**. Verify body invariance programmatically by hashing the note body before and after wiring.
2. **The wiki is disposable.** Everything in `Wiki/` is compiled by an agent from the source layer, with every claim citing a source note (`[[note name]]`) and its passage. If a synthesis drifts or goes stale, you can delete and recompile it directly from the immutable sources.

## Folder taxonomy

| Folder | Layer | Purpose |
|---|---|---|
| `Inbox/` | staging | Zero-friction capture drop zone (`Inbox/Archive/` for withdrawn captures) |
| `Notes/` | source | Your own thinking and wired dumps, verbatim |
| `Sources/` | source | External material you chose to keep (articles, transcripts, PDFs, emails) |
| `Meetings/` | source | Meeting notes and transcripts |
| `Daily/` | source | Daily reflections (wired in place once written) |
| `Attachments/` | source | Embedded images, audio, and reference files |
| `Private/` | source | Hard privacy barrier: never searched, served, compiled, or listed in manifests |
| `Wiki/` | wiki | AI-compiled concept, entity, synthesis, and draft pages, plus `index.md`, `log.md`, and `corrections.md` |
| `Categories/`, `Templates/` | config | Category notes, Obsidian Bases views, and capture templates |

Optional root working files (`FOCUS.md` and `TODOS.md`) sit at the vault root for one-click access: agents read them live and never edit them unless explicitly asked.

## Capture and processing loop

1. **Capture (`Inbox/`):** Drop anything that genuinely struck you (a link, thought, quote, or rough dump). Avoid over-filtering at capture time; trust your attention as the filter.
2. **Wire (`Inbox/` -> source layer):** Run a wiring pass that stamps frontmatter (`categories`, `description`, `topics`, `source`, `created`), creates separate `Sources/` notes for any external references cited inside a dump, and moves each note once into its permanent source folder. Anything ambiguous stays in `Inbox/` tagged `needs-review` with a one-line question.
3. **Compile (`source layer` -> `Wiki/`):** Update only the concept and entity pages touched by newly wired or edited sources. Record the compiled source body hash in a small state file (`Wiki/.compiled.json`) so future edits to a source automatically flag citing wiki pages as stale.

## Patterns that keep it clean at scale

- **Hub-and-facet splitting:** Once a wiki page passes ~8,000 words, split it into a short overview hub plus focused facet pages beside it (for example `Topic (architecture)`, `Topic (pricing)`), verifying with a script that every cited paragraph moved intact.
- **Open questions loop:** Keep a numbered `Wiki/syntheses/Open questions.md` for ambiguities only you can settle (who someone is, whether two names refer to the same entity, what an acronym means). Answer by number (`"Q12 yes, Q15 same person"`), save your verbatim reply in `Notes/`, and let the next compile run apply and close the question.
- **Hard privacy boundary (`Private/`):** Moving a note into `Private/` excludes it from manifests, search indexes, and wiki compilation. If a note becomes private *after* compilation, run a purge step that removes citing passages from `Wiki/` and rebuilds the search index.
