# Optional: Obsidian + LLM Wiki + Brain MCP

> **Standalone repo:** The full, ready-to-run starter vault, zero-dependency integrity tools, read-only `brain` MCP, and agent interview setup now live in their own public repository at **[github.com/KeiManne/second-brain](https://github.com/KeiManne/second-brain)**.
>
> **Agent boundary:** Do **not** install `second-brain` or any module below unless the user explicitly opts in. The core `~/.agents/context/` setup in this repo already provides lightweight shared context with zero dependencies.

This folder holds the four atomic architecture notes behind [second-brain](https://github.com/KeiManne/second-brain) for scaling `~/.agents/context/` into a full LLM-maintained personal knowledge vault in Obsidian, backed by local hybrid search and a read-only `brain` MCP server shared across T3 Code, Claude Code, Codex, Antigravity, and Claude Desktop.

**Credits and lineage:** this architecture builds directly on [Andrej Karpathy's LLM Wiki / personal knowledge base pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) ([practical write-up](https://x.com/karpathy/status/2039805659525644595)), [Steph Ango's (kepano) Obsidian vault template](https://stephango.com/vault) ([kepano-obsidian](https://github.com/kepano/kepano-obsidian)), and Google Cloud's [Open Knowledge Format (OKF v0.1)](https://github.com/GoogleCloudPlatform/knowledge-catalog/tree/main/okf).

## When to upgrade to this

Stay on the core `~/.agents/context/` setup if you have fewer than ~50 Markdown notes. Reach for these modules when you have hundreds or thousands of notes, want Obsidian as your reading and capture UI, or want agents to synthesise durable wiki pages with strict source citations and local semantic search.

## Architecture at a glance

```text
  Inbox/ ──"process my inbox"──►  SOURCE LAYER (human-owned, immutable)        ◄── you read & curate
  (capture)   wire: frontmatter    Notes/ · Sources/ · Meetings/ · Daily/ · Private/
              + move once                  │  ▲
                                   compile │  │ cite source + verbatim passage
                                           ▼  │
                                  WIKI LAYER (AI-compiled, disposable)         ◄── agents query
                                   Wiki/ (concepts · entities · syntheses · open questions)
                                           │
  Feeds (Voice/ · Sessions/ · Messages/) ──┼──► Local Hybrid Search (qmd) ──► Read-only `brain` MCP
  (searchable only; never wiki evidence)   │    (Private/ excluded hard)     (all coding & chat clients)
```

## Four atomic modules (adopt one at a time)

Each module below stands on its own. You can adopt Module 1 alone (pure Obsidian + Markdown, no MCP) and add Modules 2, 3, or 4 only when you feel the pull.

1. **[01-vault-and-wiki.md](01-vault-and-wiki.md):** Two-layer folder taxonomy, immutable source rule (body hashes), disposable compiled wiki, hub-and-facet splitting, open-questions loop, and the `Private/` barrier.
2. **[02-brain-mcp-and-search.md](02-brain-mcp-and-search.md):** Local hybrid search (`qmd`) + the 7-tool read-only `brain` MCP contract (`context`, `search`, `read`, `gather`, `entity`, `recent`, `working_file`), staleness tracking, and client access profiles.
3. **[03-feeds-and-ingestion.md](03-feeds-and-ingestion.md):** Automated searchable-only feeds (voice dictations, archived coding sessions and AI chats, messaging, bookmarks) kept cleanly outside the compiled wiki.
4. **[04-integrity-and-automation.md](04-integrity-and-automation.md):** Deterministic integrity validator, broken-link repair, sync-conflict/shrinkage guards, and scheduled `"process my inbox"` automation.

## Credits and references

- **Andrej Karpathy, "LLM Wiki" & "LLM knowledge bases"** ([gist](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f), [post](https://x.com/karpathy/status/2039805659525644595)): the core brain pattern of compiling immutable raw notes into a persistent interlinked Markdown wiki instead of re-deriving synthesis from scratch on every query ("Obsidian is the IDE, the LLM is the programmer, and the wiki is the codebase").
- **Steph Ango (kepano), Obsidian vault template** ([stephango.com/vault](https://stephango.com/vault), [github.com/kepano/kepano-obsidian](https://github.com/kepano/kepano-obsidian)): the flat frontmatter category taxonomy and Obsidian Bases views that make notes browsable without rigid nested folders.
- **Google Cloud, Open Knowledge Format (OKF v0.1)** ([spec](https://github.com/GoogleCloudPlatform/knowledge-catalog/tree/main/okf)): portable Markdown + YAML frontmatter conventions for agent-readable knowledge bases.

## Opt-in prompt (only if you want your agent to build this)

Pick only the module(s) you want and paste something like:

```text
Read optional/obsidian-brain/01-vault-and-wiki.md in multi-agent-setup and interview me to design my own local Obsidian vault structure (start with Module 1 only; do not add feeds or search daemons yet).
```
