#!/usr/bin/env python3
"""Unit tests for scripts/setup.py."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "skills" / "meditate" / "scripts"))

import audit  # noqa: E402
import setup  # noqa: E402


class SetupTests(unittest.TestCase):
    def test_dry_run_makes_zero_changes_and_apply_passes_strict_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            (home / ".t3" / "userdata").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            (home / ".gemini" / "config").mkdir(parents=True)
            (home / ".t3" / "userdata" / "settings.json").write_text(json.dumps({"mcpGatewayEnabled": True}) + "\n")
            # 0-byte mcp_config.json (as left by Antigravity) must be handled cleanly
            (home / ".gemini" / "config" / "mcp_config.json").write_text("")

            dry_actions = setup.run_setup(
                home,
                apply=False,
                include_adversarial_review=True,
                disable_claude_automemory=True,
                repo_root=REPO_ROOT,
            )
            self.assertGreater(len(dry_actions), 8)
            self.assertFalse((home / ".claude").exists())
            self.assertFalse((home / ".agents").exists())

            applied = setup.run_setup(
                home,
                apply=True,
                include_adversarial_review=True,
                disable_claude_automemory=True,
                repo_root=REPO_ROOT,
            )
            self.assertEqual(len(applied), len(dry_actions))

            # Re-running apply must be completely idempotent (zero actions)
            second = setup.run_setup(
                home,
                apply=True,
                include_adversarial_review=True,
                disable_claude_automemory=True,
                repo_root=REPO_ROOT,
            )
            self.assertEqual(second, [])

            # Audit of the installed home must be 100% green including clean Antigravity plugin & global MCP
            rep = audit.run_audit(home)
            self.assertEqual(rep["issues"], [])
            self.assertTrue(rep["shared_memory"]["index_exists"])
            self.assertTrue(rep["context"]["exists"])
            self.assertTrue(rep["context"]["index_exists"])
            self.assertGreaterEqual(rep["context"]["file_count"], 4)
            self.assertIs(rep["private_memories"]["claude_auto_memory_enabled"], False)
            self.assertEqual(rep["skills"]["claude_skill_count"], 3)
            self.assertEqual(rep["skills"]["agents_skill_count"], 3)
            self.assertTrue(rep["instructions"]["agents_md_exists"])
            self.assertTrue(rep["instructions"]["claude_md_links_to_canonical"])
            self.assertTrue(rep["instructions"]["codex_agents_links_to_canonical"])
            self.assertTrue(rep["instructions"]["antigravity_rule_includes_canonical"])
            self.assertTrue(rep["instructions"]["antigravity_skills_json_configured"])
            self.assertTrue(rep["instructions"]["session_handoff_installed"])
            self.assertTrue(rep["instructions"]["session_handoff_t3"])
            self.assertTrue(rep["instructions"]["session_handoff_codex"])
            self.assertTrue(rep["instructions"]["session_handoff_antigravity"])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(audit.main(["--home", str(home), "--strict"]), 0)

    def test_preserves_modes_dotfiles_symlinks_user_configs_and_mode_700_backups(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            home = tmp / "home"
            dotfiles = tmp / "dotfiles"
            dotfiles.mkdir()
            (home / ".claude").mkdir(parents=True)
            (home / ".codex").mkdir(parents=True)
            (home / ".t3" / "userdata").mkdir(parents=True)
            (home / ".gemini" / "config").mkdir(parents=True)
            (home / ".agents" / "memory").mkdir(parents=True)

            # Symlinked CLAUDE.md into a dotfiles repo must remain a symlink after update
            dot_claude = dotfiles / "CLAUDE.md"
            dot_claude.write_text("# My Personal Rules\nAlways use pnpm.\n")
            os.symlink(dot_claude, home / ".claude" / "CLAUDE.md")

            # Mode 0600 secret-bearing configs must keep mode 0600
            t3_settings = home / ".t3" / "userdata" / "settings.json"
            t3_settings.write_text(json.dumps({"secret": "keep"}) + "\n")
            os.chmod(t3_settings, 0o600)

            codex_toml = home / ".codex" / "config.toml"
            codex_toml.write_text('model = "gpt-5"\n')
            os.chmod(codex_toml, 0o600)

            (home / ".claude" / "settings.json").write_text(json.dumps({"model": "opus", "custom": True}))
            (home / ".codex" / "AGENTS.md").write_text("# Old Codex Rules\n")
            (home / ".gemini" / "config" / "skills.json").write_text(
                json.dumps({"entries": [{"path": "/custom/skills"}]})
            )
            (home / ".agents" / "memory" / "preferences.md").write_text("# Keep my notes\n")

            # Dry run must clearly announce replace (backup) for existing real ~/.codex/AGENTS.md
            dry = setup.run_setup(home, apply=False, disable_claude_automemory=True, repo_root=REPO_ROOT)
            self.assertTrue(any("replace (backup)" in a and "AGENTS.md" in a for a in dry))

            setup.run_setup(home, apply=True, disable_claude_automemory=True, repo_root=REPO_ROOT)

            # Dotfiles symlink preserved for BOTH ~/.claude/CLAUDE.md and ~/.agents/AGENTS.md
            self.assertTrue((home / ".claude" / "CLAUDE.md").is_symlink())
            self.assertTrue((home / ".agents" / "AGENTS.md").is_symlink())
            self.assertEqual((home / ".agents" / "AGENTS.md").resolve(), dot_claude.resolve())
            self.assertIn("Always use pnpm.", dot_claude.read_text())
            self.assertIn(setup.MARKER_START, dot_claude.read_text())
            # Re-run must be completely idempotent
            self.assertEqual(setup.run_setup(home, apply=True, disable_claude_automemory=True, repo_root=REPO_ROOT), [])

            # File modes 0600 preserved
            self.assertEqual(os.stat(t3_settings).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(codex_toml).st_mode & 0o777, 0o600)

            # Existing settings & skills.json & memory preserved
            settings = json.loads((home / ".claude" / "settings.json").read_text())
            self.assertEqual(settings["model"], "opus")
            self.assertIs(settings["autoMemoryEnabled"], False)
            skills_cfg = json.loads((home / ".gemini" / "config" / "skills.json").read_text())
            paths = [e["path"] for e in skills_cfg["entries"]]
            self.assertIn("/custom/skills", paths)
            self.assertIn(str(home / ".claude" / "skills"), paths)
            self.assertEqual((home / ".agents" / "memory" / "preferences.md").read_text(), "# Keep my notes\n")

            # Backup created with 0700 permissions
            backups_root = home / ".agents" / "backups"
            self.assertEqual(os.stat(backups_root).st_mode & 0o777, 0o700)
            subdirs = list(backups_root.iterdir())
            self.assertEqual(len(subdirs), 1)
            self.assertEqual(os.stat(subdirs[0]).st_mode & 0o777, 0o700)
            self.assertTrue((subdirs[0] / ".codex" / "AGENTS.md").is_file())

    def test_whole_directory_skills_symlink_does_not_destroy_skills(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            (home / ".agents" / "skills").mkdir(parents=True)
            (home / ".claude").mkdir(parents=True)
            os.symlink(home / ".agents" / "skills", home / ".claude" / "skills")

            setup.run_setup(home, apply=True, repo_root=REPO_ROOT)
            self.assertTrue((home / ".agents" / "skills" / "reflect" / "SKILL.md").is_file())
            self.assertTrue((home / ".claude" / "skills" / "reflect" / "SKILL.md").is_file())
            self.assertFalse((home / ".agents" / "skills" / "reflect").is_symlink())

            # Second run must be idempotent and not crash
            second = setup.run_setup(home, apply=True, repo_root=REPO_ROOT)
            self.assertEqual(second, [])

    def test_autodetect_skips_uninstalled_harnesses_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            home.mkdir()
            setup.run_setup(
                home,
                apply=True,
                include_session_handoff=False,
                include_context=False,
                repo_root=REPO_ROOT,
            )
            self.assertFalse((home / ".codex").exists())
            self.assertFalse((home / ".gemini").exists())
            self.assertFalse((home / ".claude" / "settings.json").exists())
            self.assertFalse((home / ".agents" / "mcp").exists())
            self.assertFalse((home / ".agents" / "context").exists())
            self.assertTrue((home / ".agents" / "skills" / "reflect" / "SKILL.md").is_file())
            self.assertTrue((home / ".agents" / "skills" / "meditate" / "SKILL.md").is_file())

    def test_preflight_validation_toml_variants_and_orphan_markers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            (home / ".gemini" / "config").mkdir(parents=True)
            (home / ".gemini" / "config" / "skills.json").write_text("{broken json", encoding="utf-8")

            # Corrupt JSON must fail BEFORE writing ~/.claude/CLAUDE.md
            with self.assertRaises(RuntimeError):
                setup.run_setup(home, apply=True, repo_root=REPO_ROOT)
            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())

            # Orphan start marker raises cleanly
            (home / ".gemini" / "config" / "skills.json").write_text("{}", encoding="utf-8")
            (home / ".claude").mkdir(parents=True)
            (home / ".claude" / "CLAUDE.md").write_text(f"# Hi\n{setup.MARKER_START}\nunclosed\n")
            with self.assertRaises(RuntimeError):
                setup.run_setup(home, apply=True, repo_root=REPO_ROOT)

            # TOML upsert handles quoted header + comment, preserves enabled=false, trailing comments, and CRLF
            existing_toml = (
                'model = "gpt-5"\r\n\r\n'
                '[mcp_servers."session-handoff"] # comment\r\n'
                "enabled = false\r\n"
                'command = "/old/python3"\r\n'
                'args = [\r\n  "/old.py"\r\n]\r\n'
                "# comment for next section\r\n"
                "[mcp_servers.other]\r\n"
                'command = "npx"\r\n'
            )
            updated, changed = setup._upsert_codex_toml_mcp(existing_toml, "session-handoff", "/usr/bin/python3", ["-B", "/new.py"])
            self.assertTrue(changed)
            self.assertIn("enabled = false\r\n", updated)
            self.assertIn("# comment for next section\r\n[mcp_servers.other]\r\n", updated)
            self.assertIn('args = ["-B", "/new.py"]\r\n', updated)
            # Second call is idempotent even with CRLF
            updated2, changed2 = setup._upsert_codex_toml_mcp(updated, "session-handoff", "/usr/bin/python3", ["-B", "/new.py"])
            self.assertFalse(changed2)
            self.assertEqual(updated2, updated)

            # Inline table syntax raises cleanly instead of emitting a duplicate table
            with self.assertRaises(RuntimeError):
                setup._upsert_codex_toml_mcp('mcp_servers.session-handoff = { command = "python3" }\n', "session-handoff", "/usr/bin/python3", ["-B", "/new.py"])
            with self.assertRaises(RuntimeError):
                setup._upsert_codex_toml_mcp('[mcp_servers]\nsession-handoff = { command = "python3" }\n', "session-handoff", "/usr/bin/python3", ["-B", "/new.py"])

            # Hash '#' inside an existing args string must not drop subsequent keys like enabled = false
            hash_toml = (
                '  [mcp_servers.session-handoff]\n'
                'command = "/old/python3"\n'
                'args = ["-B", "/path/#1/old.py"]\n'
                'enabled = false\n'
            )
            upd_hash, ch_hash = setup._upsert_codex_toml_mcp(hash_toml, "session-handoff", "/usr/bin/python3", ["-B", "/new.py"])
            self.assertTrue(ch_hash)
            self.assertIn("enabled = false\n", upd_hash)

    def test_skips_duplicate_antigravity_rule_dangling_skills_and_symlink_replace_label(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.parent.mkdir(parents=True)
            claude_md.write_text("# Global\n")

            # Existing enabled migrated-settings plugin already includes CLAUDE.md
            mig = home / ".gemini" / "config" / "plugins" / "migrated-settings"
            (mig / "rules").mkdir(parents=True)
            (mig / "plugin.json").write_text(json.dumps({"name": "migrated-settings"}))
            (mig / "rules" / "claude.md").write_text(f"---\ntrigger: always_on\n---\n\n@[Global]({claude_md})\n")

            # Existing ~/.codex/AGENTS.md symlink pointing elsewhere must report 'replace symlink'
            (home / ".codex").mkdir(parents=True)
            other = home / "other.md"
            other.write_text("# Other\n")
            os.symlink(other, home / ".codex" / "AGENTS.md")

            dry = setup.run_setup(home, apply=False, repo_root=REPO_ROOT)
            self.assertTrue(any("replace symlink" in a and "AGENTS.md" in a for a in dry))
            self.assertFalse(any("plugins/multi-agent" in a for a in dry))

            setup.run_setup(home, apply=True, repo_root=REPO_ROOT)
            self.assertFalse((home / ".gemini" / "config" / "plugins" / "multi-agent").exists())
            rep = audit.run_audit(home)
            self.assertEqual(rep["issues"], [])

            # Dangling ~/.claude/skills symlink fails pre-flight before modifying anything
            home2 = Path(td) / "home2"
            (home2 / ".claude").mkdir(parents=True)
            os.symlink(home2 / "missing-skills-target", home2 / ".claude" / "skills")
            with self.assertRaises(RuntimeError):
                setup.run_setup(home2, apply=True, repo_root=REPO_ROOT)
            self.assertFalse((home2 / ".claude" / "CLAUDE.md").exists())

    def test_inspect_detects_private_memories_and_stray_home_agents(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            mdir = home / ".claude" / "projects" / "-proj-x" / "memory"
            mdir.mkdir(parents=True)
            (mdir / "MEMORY.md").write_text("# Old\n")
            (home / "AGENTS.md").write_text("# Stray\n")

            info = setup.inspect_machine(home)
            self.assertEqual(info["claude_private_memory_files"], 1)
            self.assertEqual(info["stray_home_instructions"], ["AGENTS.md"])

    def test_custom_context_dir_pointer_and_missing_dir_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            home = tmp / "home"
            home.mkdir()
            notes = tmp / "existing-notes"
            notes.mkdir()
            (notes / "my-note.md").write_text("# My Existing Note\n", encoding="utf-8")

            # Nonexistent --context-dir fails pre-flight before writing anything
            with self.assertRaises(RuntimeError):
                setup.run_setup(home, apply=True, context_dir=tmp / "does-not-exist", repo_root=REPO_ROOT)
            self.assertFalse((home / ".agents" / "AGENTS.md").exists())
            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())

            # Valid --context-dir writes ~/.agents/context.json without dumping templates into notes/
            setup.run_setup(home, apply=True, context_dir=notes, repo_root=REPO_ROOT)
            self.assertFalse((home / ".agents" / "context").exists())
            self.assertFalse((notes / "about.md").exists())
            cfg = json.loads((home / ".agents" / "context.json").read_text(encoding="utf-8"))
            self.assertEqual(Path(cfg["path"]).resolve(), notes.resolve())

            # Second run with no --context-dir respects existing context.json and stays idempotent
            second = setup.run_setup(home, apply=True, repo_root=REPO_ROOT)
            self.assertEqual(second, [])
            rep = audit.run_audit(home)
            self.assertEqual(rep["issues"], [])
            self.assertTrue(rep["context"]["is_custom"])
            self.assertEqual(rep["context"]["file_count"], 1)

    def test_migrates_existing_regular_claude_md_to_central_agents_md(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            (home / ".claude").mkdir(parents=True)
            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.write_text("# Personal Claude Rules\nPrefer ripgrep.\n", encoding="utf-8")
            os.chmod(claude_md, 0o600)

            dry = setup.run_setup(home, apply=False, include_session_handoff=False, repo_root=REPO_ROOT)
            self.assertTrue(any("migrate (backup)" in a and "CLAUDE.md" in a for a in dry))

            setup.run_setup(home, apply=True, include_session_handoff=False, repo_root=REPO_ROOT)
            agents_md = home / ".agents" / "AGENTS.md"
            self.assertTrue(agents_md.is_file() and not agents_md.is_symlink())
            self.assertTrue(claude_md.is_symlink())
            self.assertEqual(claude_md.resolve(), agents_md.resolve())
            self.assertEqual(os.stat(agents_md).st_mode & 0o777, 0o600)
            txt = agents_md.read_text(encoding="utf-8")
            self.assertIn("Prefer ripgrep.", txt)
            self.assertIn(setup.MARKER_START, txt)

            # Second run must be completely idempotent and pass strict audit
            self.assertEqual(setup.run_setup(home, apply=True, include_session_handoff=False, repo_root=REPO_ROOT), [])
            rep = audit.run_audit(home)
            self.assertEqual(rep["issues"], [])

    def test_apply_t3_defaults_preserves_user_values_mode_and_example_json(self) -> None:
        # Validate reference template JSON parses cleanly
        example = json.loads((REPO_ROOT / "templates" / "t3-settings.example.json").read_text(encoding="utf-8"))
        self.assertTrue(example["mcpGatewayEnabled"])

        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            t3_settings = home / ".t3" / "userdata" / "settings.json"
            t3_settings.parent.mkdir(parents=True)
            t3_settings.write_text(json.dumps({"defaultRuntimeMode": "approval-required"}) + "\n", encoding="utf-8")
            os.chmod(t3_settings, 0o600)

            setup.run_setup(home, apply=True, apply_t3_defaults=True, repo_root=REPO_ROOT)
            saved = json.loads(t3_settings.read_text(encoding="utf-8"))
            # User-chosen value preserved; unset defaults populated; mode 0600 preserved
            self.assertEqual(saved["defaultRuntimeMode"], "approval-required")
            self.assertIs(saved["mcpGatewayEnabled"], True)
            self.assertEqual(saved["idleCompaction"], "onReturn")
            self.assertIs(saved["sidebarAutoSettleOnMerge"], False)
            self.assertIn("session-handoff", saved["mcpServers"])
            self.assertEqual(os.stat(t3_settings).st_mode & 0o777, 0o600)

            # Second run must be completely idempotent
            self.assertEqual(setup.run_setup(home, apply=True, apply_t3_defaults=True, repo_root=REPO_ROOT), [])


if __name__ == "__main__":
    unittest.main()
