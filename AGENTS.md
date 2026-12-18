# Multi-Agent Setup Repository

If a user asked you to set up their shared multi-agent environment from this repo, read and follow [SETUP.md](SETUP.md). Do not install or propose anything inside `optional/` unless the user explicitly asks for it.

If you are editing this repo itself:
- Keep everything zero-dependency (Python 3 standard library + plain Markdown).
- Never hardcode personal usernames, private company secrets, or external vault dependencies.
- Run `python3 -m unittest discover -s tests -v` after any script change.
