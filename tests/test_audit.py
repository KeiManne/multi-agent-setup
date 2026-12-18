#!/usr/bin/env python3
"""Unit tests for skills/meditate/scripts/audit.py."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "meditate" / "scripts"))

from audit import format_markdown, main as audit_main, run_audit  # noqa: E402


class AuditTests(unittest.TestCase):
    def _make_home(self, tmp: Path) -> Path:
        home = tmp / "home"
        (home / ".claude" / "skills").mkdir(parents=True)
        (home / ".claude" / "projects" / "-proj-a" / "memory").mkdir(parents=True)
        (home / ".agents" / "skills").mkdir(parents=True)
        (home / ".agents" / "memory").mkdir(parents=True)
        (home / ".codex" / "skills").mkdir(parents=True)
        (home / ".gemini" / "config" / "plugins" / "migrated-settings" / "rules").mkdir(parents=True)
        return home

    def test_detects_orphans_anchors_dangling_symlinks_and_dual_caps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = self._make_home(Path(td))
            mem = home / ".agents" / "memory"
            (mem / "INDEX.md").write_text(
                "# Index\n"
                "- [good.md](good.md#section): mentions `other/AGENTS.md` in prose\n"
                "- [dense.md](./dense.md)\n"
                "- [escape](../outside.md)\n"
                "- [missing.md](missing.md)\n"
            )
            (mem / "good.md").write_text("# Good\n" + "line\n" * 65)
            (mem / "dense.md").write_text("# Dense\n" + ("word " * 1000) + "\n")
            (mem / "orphan.md").write_text("# Orphan\nshort\n")
            os.symlink(mem / "does-not-exist.md", mem / "dangling.md")
            (mem / ".git").mkdir()
            (mem / ".git" / "ignored.md").write_text("# Ignored\n")

            report = run_audit(home)
            sm = report["shared_memory"]
            self.assertEqual(sm["orphans"], ["orphan.md"])
            self.assertEqual(sm["broken_links"], ["../outside.md", "missing.md"])
            self.assertEqual(sm["broken_symlinks"], ["dangling.md"])
            self.assertEqual([f["path"] for f in sm["oversized"]], ["dense.md", "good.md"])
            self.assertEqual(sm["file_count"], 4)

    def test_detects_nested_private_memories_and_wal_codex_db(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = self._make_home(Path(td))
            (home / ".claude" / "settings.json").write_text(json.dumps({"autoMemoryEnabled": False}))
            mdir = home / ".claude" / "projects" / "-proj-a" / "memory"
            (mdir / "leak.md").write_text("leak\n")
            (mdir / "nested").mkdir()
            (mdir / "nested" / "state.json").write_text("{}\n")

            db = home / ".codex" / "memories_1.sqlite"
            conn = sqlite3.connect(db)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("CREATE TABLE stage1_outputs (id INTEGER)")
            conn.execute("INSERT INTO stage1_outputs VALUES (1)")
            conn.commit()
            conn.close()

            report = run_audit(home)
            pm = report["private_memories"]
            self.assertIs(pm["claude_auto_memory_enabled"], False)
            self.assertEqual(pm["claude_memory_files"], 2)
            self.assertEqual(pm["codex_stage1_rows"], 1)

    def test_detects_skill_drift_dangling_symlinks_and_stray_home_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = self._make_home(Path(td))
            s1 = home / ".claude" / "skills" / "alpha"
            s1.mkdir()
            (s1 / "SKILL.md").write_text("---\nname: alpha\ndescription: short\n---\n# Alpha\n")

            s2 = home / ".agents" / "skills" / "beta"
            s2.mkdir()
            (s2 / "SKILL.md").write_text("---\nname: beta\ndescription: short\n---\n# Beta\n")

            os.symlink(home / "nonexistent", home / ".claude" / "skills" / "dangling")
            (home / "AGENTS.md").write_text("# Stray\n")

            report = run_audit(home)
            sk = report["skills"]
            self.assertEqual(sk["claude_only_missing_in_codex"], ["alpha"])
            self.assertEqual(sk["agents_only_missing_in_claude"], ["beta"])
            self.assertEqual(len(sk["broken_symlinks"]), 1)
            self.assertEqual(report["instructions"]["stray_home_instructions"], ["AGENTS.md"])
            md = format_markdown(report)
            self.assertIn("stray home-root files", md)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(audit_main(["--home", str(home), "--strict"]), 1)

    def test_antigravity_plugin_requires_manifest_and_enabled_state_plus_claude_cli_mcp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = self._make_home(Path(td))
            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.write_text("# Global\n")
            pdir = home / ".gemini" / "config" / "plugins" / "migrated-settings"
            (pdir / "rules" / "claude.md").write_text(f"@[Global]({claude_md})\n")

            # Without plugin.json, rule is NOT considered active
            rep = run_audit(home)
            self.assertFalse(rep["instructions"]["antigravity_rule_includes_canonical"])

            # Adding plugin.json activates it (even on legacy ~/.claude/CLAUDE.md-only home)
            (pdir / "plugin.json").write_text(json.dumps({"name": "migrated-settings"}))
            rep = run_audit(home)
            self.assertEqual(rep["instructions"]["canonical_label"], "~/.claude/CLAUDE.md")
            self.assertTrue(rep["instructions"]["antigravity_rule_includes_canonical"])

            # Disabling in config.json turns it off again
            (home / ".gemini" / "config" / "config.json").write_text(
                json.dumps({"plugins": {"migrated-settings": {"enabled": False}}})
            )
            rep = run_audit(home)
            self.assertFalse(rep["instructions"]["antigravity_rule_includes_canonical"])

            # ~/.claude.json session-handoff registration is detected
            (home / ".claude.json").write_text(json.dumps({"mcpServers": {"session-handoff": {"command": "python3"}}}))
            rep = run_audit(home)
            self.assertTrue(rep["instructions"]["session_handoff_claude_cli"])

    def test_context_audit_allows_long_docs_and_flags_missing_custom_folder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = self._make_home(Path(td))
            ctx = home / ".agents" / "context"
            ctx.mkdir(parents=True)
            # Context docs are intentionally exempt from the 60-line operational cap
            (ctx / "long-brief.md").write_text("# Long Brief\n" + "line\n" * 200, encoding="utf-8")
            rep = run_audit(home)
            self.assertEqual(rep["context"]["file_count"], 1)
            self.assertFalse(any("context" in i.lower() for i in rep["issues"]))

            # Missing custom context dir configured in context.json must be flagged
            (home / ".agents" / "context.json").write_text(json.dumps({"path": str(home / "gone-notes")}), encoding="utf-8")
            rep2 = run_audit(home)
            self.assertFalse(rep2["context"]["exists"])
            self.assertTrue(any("Configured context directory missing" in i for i in rep2["issues"]))


if __name__ == "__main__":
    unittest.main()
