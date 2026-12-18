# Optional Modules

> **Agent boundary:** Do **not** install, scaffold, or recommend anything inside `optional/` during standard [SETUP.md](../SETUP.md) onboarding unless the user explicitly asks for it. The core setup is complete on its own.

Everything here is an atomic, opt-in blueprint for users who outgrow the zero-dependency core setup and want heavier local infrastructure. Each module is self-contained so you can adopt one piece without pulling in the rest.

## Available blueprints

- **[obsidian-brain/](obsidian-brain/README.md):** High-level architecture for an LLM-maintained Obsidian second brain built on [Andrej Karpathy's LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) and [Steph Ango's (kepano) Obsidian vault template](https://stephango.com/vault): an immutable source layer, disposable compiled wiki, local hybrid search (`qmd`), read-only `brain` MCP server, searchable-only capture feeds, and deterministic integrity checks. Split into four independent modules (`01` through `04`).
