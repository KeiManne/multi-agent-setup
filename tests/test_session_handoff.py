#!/usr/bin/env python3
"""Unit tests for mcp/session_handoff.py."""

from __future__ import annotations

import datetime as dt
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "mcp"))

import session_handoff as sh  # noqa: E402


def _iso_now(offset_seconds: int = 0) -> str:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=offset_seconds)).isoformat().replace("+00:00", "Z")


class SessionHandoffTests(unittest.TestCase):
    def _build_fixture_home(self, tmp: Path) -> Path:
        home = tmp / "home"
        home.mkdir()

        # 1. T3 Code SQLite fixture (1 legacy creationSource='server' thread + 1 'web' thread + 1 subagent)
        t3_dir = home / ".t3" / "userdata"
        t3_dir.mkdir(parents=True)
        t3_db = t3_dir / "statev2.sqlite"
        conn = sqlite3.connect(t3_db)
        conn.executescript(
            """
            CREATE TABLE projection_projects (project_id TEXT, workspace_root TEXT, deleted_at TEXT);
            CREATE TABLE orchestration_v2_projection_threads (
                thread_id TEXT, project_id TEXT, title TEXT, default_provider TEXT,
                created_at TEXT, updated_at TEXT, deleted_at TEXT, payload_json TEXT
            );
            CREATE TABLE orchestration_v2_projection_messages (
                message_id TEXT, thread_id TEXT, node_id TEXT, run_id TEXT, role TEXT,
                created_at TEXT, updated_at TEXT, payload_json TEXT
            );
            CREATE TABLE orchestration_v2_projection_subagents (child_thread_id TEXT);
            CREATE TABLE orchestration_v2_projection_provider_threads (thread_id TEXT, owner_node_id TEXT, driver TEXT, payload_json TEXT);
            CREATE TABLE orchestration_v2_projection_turn_items (
                thread_id TEXT, parent_item_id TEXT, type TEXT, status TEXT, payload_json TEXT
            );
            """
        )
        now = _iso_now(-60)
        older = _iso_now(-400)
        conn.execute("INSERT INTO projection_projects VALUES ('p1', '/work/outbound-mvp', NULL)")
        conn.execute(
            "INSERT INTO orchestration_v2_projection_threads VALUES ('t3-thr-1', 'p1', 'Outbound MVP engine', 'codex', ?, ?, NULL, ?)",
            (now, now, json.dumps({"branch": "feat/outbound"})),
        )
        conn.execute(
            "INSERT INTO orchestration_v2_projection_threads VALUES ('t3-legacy', 'p1', 'Continue the checklist', 'claudeAgent', ?, ?, NULL, ?)",
            (older, older, json.dumps({"branch": "main"})),
        )
        conn.execute(
            "INSERT INTO orchestration_v2_projection_threads VALUES ('t3-sub-1', 'p1', 'Subagent helper', 'claudeAgent', ?, ?, NULL, ?)",
            (now, now, json.dumps({"lineage": {"relationshipToParent": "subagent"}})),
        )
        conn.execute("INSERT INTO orchestration_v2_projection_subagents VALUES ('t3-sub-1')")
        conn.execute(
            "INSERT INTO orchestration_v2_projection_provider_threads VALUES ('t3-thr-1', NULL, 'claudeAgent', ?)",
            (json.dumps({"nativeThreadRef": {"nativeId": "claude-claimed-1"}}),),
        )
        conn.execute(
            "INSERT INTO orchestration_v2_projection_messages VALUES ('m1', 't3-thr-1', 'n1', 'r1', 'user', ?, ?, ?)",
            (now, now, json.dumps({"createdBy": "user", "creationSource": "web", "text": "Build outbound sequencer with key " + "sk-" + "ant-1234567890abcdef"})),
        )
        conn.execute(
            "INSERT INTO orchestration_v2_projection_messages VALUES ('m2', 't3-thr-1', 'n1', 'r1', 'assistant', ?, ?, ?)",
            (now, now, json.dumps({"creationSource": "server", "text": "Implemented the sequencer in src/outbound.ts."})),
        )
        # Legacy pre-9-Dec message using creationSource='server'
        conn.execute(
            "INSERT INTO orchestration_v2_projection_messages VALUES ('m3', 't3-legacy', 'n2', 'r2', 'user', ?, ?, ?)",
            (older, older, json.dumps({"createdBy": "user", "creationSource": "server", "text": "Legacy server-sourced prompt"})),
        )
        conn.execute(
            "INSERT INTO orchestration_v2_projection_messages VALUES ('m4', 't3-legacy', 'n2', 'r2', 'assistant', ?, ?, ?)",
            (older, older, json.dumps({"creationSource": "server", "text": "Legacy assistant response"})),
        )
        # Real T3 file_change schema carries fileName + changes
        conn.execute(
            "INSERT INTO orchestration_v2_projection_turn_items VALUES ('t3-thr-1', NULL, 'file_change', 'completed', ?)",
            (json.dumps({"fileName": "src/outbound.ts", "changes": [{"path": "src/outbound.ts"}]}),),
        )
        conn.commit()
        conn.close()

        # 2. Claude Code JSONL fixtures (1 normal with ai-title + task-notification noise, 1 claimed by T3, 1 Private folder)
        cdir = home / ".claude" / "projects" / "-work-billing"
        cdir.mkdir(parents=True)
        (cdir / "claude-free-1.jsonl").write_text(
            "\n".join([
                json.dumps({"type": "ai-title", "sessionId": "claude-free-1", "aiTitle": "Stripe webhook retry fix"}),
                json.dumps({"type": "user", "sessionId": "claude-free-1", "cwd": "/work/billing", "gitBranch": "fix/stripe", "timestamp": _iso_now(-120), "message": {"content": "Fix duplicate Stripe webhook retries"}}),
                json.dumps({"type": "user", "sessionId": "claude-free-1", "cwd": "/work/billing", "timestamp": _iso_now(-115), "message": {"content": "<task-notification>background job finished</task-notification>"}}),
                json.dumps({"type": "assistant", "sessionId": "claude-free-1", "cwd": "/work/billing", "timestamp": _iso_now(-110), "message": {"content": [
                    {"type": "text", "text": "Added idempotency check in webhooks.ts"},
                    {"type": "tool_use", "id": "tu1", "name": "Edit", "input": {"file_path": "/work/billing/webhooks.ts"}},
                ]}}),
            ]) + "\n",
            encoding="utf-8",
        )
        (cdir / "claude-claimed-1.jsonl").write_text(
            json.dumps({"type": "user", "sessionId": "claude-claimed-1", "cwd": "/work/outbound-mvp", "timestamp": _iso_now(-90), "message": {"content": "Claimed by T3"}}) + "\n",
            encoding="utf-8",
        )
        (cdir / "claude-priv.jsonl").write_text(
            json.dumps({"type": "user", "sessionId": "claude-priv", "cwd": "/work/Vault/Private/journal", "timestamp": _iso_now(-80), "message": {"content": "Secret diary"}}) + "\n",
            encoding="utf-8",
        )

        # 3. Codex JSONL fixture (real FileChange dict shape, plus exec and subagent skipped)
        xdir = home / ".codex" / "sessions" / "2026" / "12" / "18"
        xdir.mkdir(parents=True)
        (xdir / "rollout-2026-12-18T00-00-00-codex-1.jsonl").write_text(
            "\n".join([
                json.dumps({"type": "session_meta", "timestamp": _iso_now(-200), "payload": {"id": "codex-1", "cwd": "/work/pricing", "source": "cli", "git": {"branch": "feat/tiers"}}}),
                json.dumps({"type": "event_msg", "timestamp": _iso_now(-195), "payload": {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"text": "Refactor annual pricing calculator"}]}}}),
                json.dumps({"type": "event_msg", "timestamp": _iso_now(-190), "payload": {"type": "item_completed", "item": {"type": "AgentMessage", "content": [{"text": "Updated pricing tiers in calc.ts"}]}}}),
                json.dumps({"type": "event_msg", "timestamp": _iso_now(-185), "payload": {"type": "item_completed", "item": {"type": "FileChange", "status": "completed", "changes": {"calc.ts": {"type": "update"}}}}}),
            ]) + "\n",
            encoding="utf-8",
        )
        (xdir / "rollout-codex-exec.jsonl").write_text(
            json.dumps({"type": "session_meta", "timestamp": _iso_now(-180), "payload": {"id": "codex-exec", "cwd": "/work/pricing", "source": "exec"}}) + "\n",
            encoding="utf-8",
        )
        (xdir / "rollout-codex-sub.jsonl").write_text(
            json.dumps({"type": "session_meta", "timestamp": _iso_now(-175), "payload": {"id": "codex-sub", "cwd": "/work/pricing", "source": {"subagent": "review"}}}) + "\n",
            encoding="utf-8",
        )

        # 4. Antigravity SQLite + transcript fixtures (including short fractional timestamp & antigravity-ide root)
        agy_root = home / ".gemini" / "antigravity"
        logs = agy_root / "brain" / "agy-conv-1" / ".system_generated" / "logs"
        logs.mkdir(parents=True)
        short_frac_ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.42Z")
        (logs / "transcript_full.jsonl").write_text(
            "\n".join([
                json.dumps({"type": "USER_INPUT", "step_index": 1, "created_at": short_frac_ts, "content": "<t3_code_instructions>rules</t3_code_instructions><user_request>User message:\nDesign onboarding checklist flow</user_request>"}),
                json.dumps({"type": "PLANNER_RESPONSE", "step_index": 2, "created_at": short_frac_ts, "content": "Built a 3-step onboarding checklist."}),
            ]) + "\n",
            encoding="utf-8",
        )
        adb = sqlite3.connect(agy_root / "conversation_summaries.db")
        adb.execute(
            "CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT, preview TEXT, last_modified_time TEXT, workspace_uris TEXT, parent_conversation_id TEXT, nesting_depth INTEGER)"
        )
        adb.execute(
            "INSERT INTO conversation_summaries VALUES ('agy-conv-1', 'Onboarding checklist', 'Design onboarding', ?, ?, NULL, 0)",
            (short_frac_ts, json.dumps(["file:///work/onboarding-app"])),
        )
        adb.execute(
            "INSERT INTO conversation_summaries VALUES ('agy-nested', 'Child agent', 'Hidden', ?, ?, 'agy-conv-1', 1)",
            (short_frac_ts, json.dumps(["file:///work/onboarding-app"])),
        )
        adb.commit()
        adb.close()

        # Secondary Antigravity root (~/.gemini/antigravity-ide)
        agy_ide = home / ".gemini" / "antigravity-ide"
        ide_logs = agy_ide / "brain" / "agy-ide-1" / ".system_generated" / "logs"
        ide_logs.mkdir(parents=True)
        (ide_logs / "transcript.jsonl").write_text(
            json.dumps({"type": "USER_INPUT", "step_index": 1, "created_at": short_frac_ts, "content": "Fix IDE sidebar layout"}) + "\n",
            encoding="utf-8",
        )
        idb = sqlite3.connect(agy_ide / "conversation_summaries.db")
        idb.execute(
            "CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT, preview TEXT, last_modified_time TEXT, workspace_uris TEXT, parent_conversation_id TEXT, nesting_depth INTEGER)"
        )
        idb.execute(
            "INSERT INTO conversation_summaries VALUES ('agy-ide-1', 'IDE sidebar layout', 'Fix IDE sidebar', ?, ?, NULL, 0)",
            (short_frac_ts, json.dumps(["file:///work/ide-plugin"])),
        )
        idb.commit()
        idb.close()
        return home

    def test_redaction_and_private_paths(self) -> None:
        # Build synthetic fixtures via concatenation so GitHub push protection does not flag test strings
        cases = [
            ("postgresql://alice:SuperSecret99!@db.local/app", "SuperSecret99!"),
            ("sk-" + "ant-1234567890abcdef1234", "1234567890abcdef"),
            ("ghp_" + "abcdefghijklmnopqrstuvwxyz1234", "abcdefghij"),
            ("Bearer " + "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "abcdef1234567890", "eyJhbGci"),
            ("OPENAI_API_KEY=" + "sk-" + "proj-abc1234567890abcdef123456", "abc1234567890"),
            ("DATABASE_PASSWORD=" + "super_secret_pw_99", "super_secret_pw_99"),
            ("AWS_SECRET_ACCESS_KEY=" + "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "wJalrXUtnFEMI"),
            ('{"password": "myJsonPassword123"}', "myJsonPassword123"),
            ('{"apiKey":"secretApiKey999"}', "secretApiKey999"),
            ("-----BEGIN " + "PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEF\n-----END " + "PRIVATE KEY-----", "MIIEvQIBADAN"),
            ("glpat-" + "abcdef1234567890", "abcdef1234567890"),
            ("xapp-" + "1-A0123456789-1234567890123-abcdef123456", "A0123456789"),
            ("xoxe-" + "1-MyToken1234567890abcdef", "MyToken1234567890"),
            ("SG." + "abcdefghijklmnop." + "1234567890abcdef", "abcdefghijklmnop"),
            ("PGPASSWORD=" + "pgsecret999", "pgsecret999"),
            ("TOKEN=" + "generic_token_value_123", "generic_token_value_123"),
            ("curl -u admin:curlSecret99 https://api.example.com", "curlSecret99"),
        ]
        for raw, secret in cases:
            red = sh.redact_secrets(raw)
            self.assertNotIn(secret, red, f"Leaked secret for sample: {raw}")
            self.assertIn("[redacted]", red, f"Missing marker for sample: {raw}")

        self.assertTrue(sh.is_private_path("/Users/alex/Vault/Private/notes"))
        self.assertTrue(sh.is_private_path("/tmp/claude-501/scratch"))
        self.assertFalse(sh.is_private_path("/private/tmp/build"))
        self.assertFalse(sh.is_private_path("/Users/alex/Documents/app"))

    def test_collect_find_and_read_across_all_four_harnesses(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = self._build_fixture_home(Path(td))
            all_items = sh.collect_sessions(home, days=7)
            ids = {s["session_id"] for s in all_items}
            self.assertEqual(
                ids,
                {"t3:t3-thr-1", "t3:t3-legacy", "claude:claude-free-1", "codex:codex-1", "agy:agy-conv-1", "agy:agy-ide-1"},
            )

            # Invariant: every listed session_id reads back cleanly with turns
            for s in all_items:
                detail = sh.read_session(home, s["session_id"])
                self.assertIsNotNone(detail, f"Listed session failed to read: {s['session_id']}")
                assert detail is not None
                self.assertGreater(len(detail["turns"]), 0, f"Zero turns for {s['session_id']}")

            # Stopword-resilient search: "continue the pricing refactor" ranks pricing above "Continue the checklist"
            pricing_hits = sh.find_sessions(home, "continue the pricing refactor")
            self.assertEqual(pricing_hits[0]["session_id"], "codex:codex-1")

            # Read T3 session redacts key and returns edited files via fileName
            t3_detail = sh.read_session(home, "t3:t3-thr-1")
            assert t3_detail is not None
            self.assertEqual(t3_detail["files"], ["src/outbound.ts"])
            self.assertNotIn("sk-ant-", t3_detail["turns"][0]["text"])
            self.assertIn("[redacted]", t3_detail["turns"][0]["text"])
            self.assertEqual(len(t3_detail["turns"]), 2)

            # Legacy creationSource='server' T3 thread reads user and assistant turns
            legacy = sh.read_session(home, "t3:t3-legacy")
            assert legacy is not None
            self.assertEqual(len(legacy["turns"]), 2)

            # Claude ai-title used, task-notification stripped, edited file captured
            c_detail = sh.read_session(home, "claude:claude-free-1")
            assert c_detail is not None
            self.assertEqual(c_detail["title"], "Stripe webhook retry fix")
            self.assertEqual(c_detail["files"], ["/work/billing/webhooks.ts"])
            self.assertNotIn("background job finished", " ".join(t["text"] for t in c_detail["turns"]))

            # Codex FileChange dict keys extracted cleanly
            x_detail = sh.read_session(home, "codex:codex-1")
            assert x_detail is not None
            self.assertEqual(x_detail["files"], ["calc.ts"])
            self.assertEqual(x_detail["branch"], "feat/tiers")

            # Antigravity short-fractional timestamp + envelope stripping
            a_detail = sh.read_session(home, "agy:agy-conv-1")
            assert a_detail is not None
            self.assertEqual(a_detail["turns"][0]["text"], "Design onboarding checklist flow")

    def test_codex_compressed_rollout_reads_thread_history_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            (home / ".codex").mkdir(parents=True)
            now_s = int(dt.datetime.now(dt.timezone.utc).timestamp())
            now_ms = now_s * 1000

            # state_5.sqlite points to nonexistent .jsonl (simulating .jsonl.zst compression)
            sdb = sqlite3.connect(home / ".codex" / "state_5.sqlite")
            sdb.execute(
                "CREATE TABLE threads (id TEXT, rollout_path TEXT, source TEXT, cwd TEXT, git_branch TEXT, title TEXT, first_user_message TEXT, preview TEXT, updated_at INTEGER, archived INTEGER)"
            )
            sdb.execute(
                "INSERT INTO threads VALUES ('cx-hist', '/missing/rollout.jsonl', 'vscode', '/work/api', 'feat/auth', 'Auth cleanup', 'Clean up auth tokens', 'Clean up auth tokens', ?, 0)",
                (now_s,),
            )
            sdb.execute(
                "INSERT INTO threads VALUES ('cx-zst-only', '/missing/older.jsonl', 'cli', '/work/api', 'main', 'Older compressed task', 'Migrate DB indexes', '', ?, 0)",
                (now_s - 60,),
            )
            sdb.execute(
                "INSERT INTO threads VALUES ('cx-sub', '', '{\"subagent\":{\"other\":\"guardian\"}}', '/work/api', '', 'Guardian', 'Check', '', ?, 0)",
                (now_s,),
            )
            sdb.execute(
                "INSERT INTO threads VALUES ('cx-arch', '', 'cli', '/work/api', '', 'Archived', 'Old', '', ?, 1)",
                (now_s,),
            )
            sdb.commit()
            sdb.close()

            # thread_history_1.sqlite holds full turns + fileChange for cx-hist
            hdb = sqlite3.connect(home / ".codex" / "thread_history_1.sqlite")
            hdb.execute(
                "CREATE TABLE thread_items (thread_id TEXT, turn_id TEXT, item_id TEXT, rollout_ordinal INTEGER, created_at_ms INTEGER, item_json TEXT, item_type TEXT)"
            )
            hdb.execute(
                "INSERT INTO thread_items VALUES ('cx-hist', 't1', 'i1', 1, ?, ?, 'userMessage')",
                (now_ms, json.dumps({"type": "userMessage", "content": [{"type": "text", "text": "Clean up auth tokens"}]})),
            )
            hdb.execute(
                "INSERT INTO thread_items VALUES ('cx-hist', 't1', 'i2', 2, ?, ?, 'agentMessage')",
                (now_ms + 1000, json.dumps({"type": "agentMessage", "text": "Removed stale token helpers."})),
            )
            hdb.execute(
                "INSERT INTO thread_items VALUES ('cx-hist', 't1', 'i3', 3, ?, ?, 'fileChange')",
                (now_ms + 2000, json.dumps({"type": "fileChange", "status": "completed", "changes": [{"path": "/work/api/auth.ts"}]})),
            )
            hdb.commit()
            hdb.close()

            cx_items = sh.scan_codex(home, since_ts=now_s - 3600, claimed=set())
            self.assertEqual([x["session_id"] for x in cx_items], ["codex:cx-hist", "codex:cx-zst-only"])

            d1 = sh.read_session(home, "codex:cx-hist")
            assert d1 is not None
            self.assertEqual(len(d1["turns"]), 2)
            self.assertEqual(d1["files"], ["/work/api/auth.ts"])

            # Thread absent from thread_history and missing .jsonl still returns a clean fallback summary
            d2 = sh.read_session(home, "codex:cx-zst-only")
            assert d2 is not None
            self.assertIn("Migrate DB indexes", d2["turns"][0]["text"])
            self.assertIn("compressed", d2["turns"][0]["text"])

    def test_large_jsonl_bounded_reader_and_path_safety(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            cdir = home / ".claude" / "projects" / "-work-big"
            cdir.mkdir(parents=True)
            big_jsonl = cdir / "big-session.jsonl"
            head_line = json.dumps({
                "type": "user",
                "sessionId": "big-session",
                "cwd": "/work/big",
                "gitBranch": "main",
                "timestamp": _iso_now(-300),
                "message": {"content": "Start giant session"},
            })
            giant_noise = json.dumps({"type": "progress", "blob": "A" * 1_650_000})
            tail_line = json.dumps({
                "type": "user",
                "sessionId": "big-session",
                "cwd": "/work/big",
                "timestamp": _iso_now(-10),
                "message": {"content": "Finish giant session"},
            })
            big_jsonl.write_text(f"{head_line}\n{giant_noise}\n{tail_line}\n", encoding="utf-8")

            scanned = sh.scan_claude(home, since_ts=0.0, claimed=set())
            self.assertEqual(len(scanned), 1)
            self.assertEqual(scanned[0]["first_prompt"], "Start giant session")
            self.assertEqual(scanned[0]["last_prompt"], "Finish giant session")
            self.assertNotIn("source_path", scanned[0])

            detail = sh.read_session(home, "claude:big-session", max_turns=5)
            assert detail is not None
            self.assertEqual(detail["turns"][-1]["text"], "Finish giant session")

            for bad in ("claude:../big-session", "codex:*", "agy:../../etc/passwd", "claude:a/b", "codex:a"):
                self.assertIsNone(sh.read_session(home, bad))

    def test_stdio_mcp_protocol_null_args_and_handoff_save(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = self._build_fixture_home(Path(td))
            reqs = [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}),
                "",  # blank line must be ignored cleanly
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": None}),
                json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "session_recent", "arguments": {"days": None, "limit": None}}}),
                json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "session_read", "arguments": {"session_id": "claude:claude-free-1", "tail": None, "max_turns": None}}}),
                json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "handoff_save", "arguments": {"project": "Bad", "summary": "Bad files type", "files": "webhooks.ts"}}}),
                json.dumps({
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {
                        "name": "handoff_save",
                        "arguments": {
                            "project": "Billing",
                            "branch": "fix/stripe",
                            "summary": "Added idempotency guard; key " + "sk-" + "ant-1234567890abcdef must not save",
                            "files": ["webhooks.ts"],
                            "next_steps": ["Run staging webhook replay"],
                        },
                    },
                }),
            ]
            inp = io.BytesIO(("\n".join(reqs) + "\n").encode("utf-8"))
            out = io.BytesIO()
            sh.serve_stdio(home, inp=inp, out=out)

            responses = [json.loads(line) for line in out.getvalue().decode("utf-8").splitlines()]
            self.assertEqual(len(responses), 6)
            self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "session-handoff")
            self.assertEqual(
                [t["name"] for t in responses[1]["result"]["tools"]],
                ["session_recent", "session_find", "session_read", "handoff_save", "context_search", "context_read"],
            )
            self.assertFalse(responses[2]["result"]["isError"])
            self.assertFalse(responses[3]["result"]["isError"])
            self.assertIn("Stripe webhook retry fix", responses[3]["result"]["content"][0]["text"])
            # String passed as files must error instead of iterating characters
            self.assertTrue(responses[4]["result"]["isError"])
            self.assertFalse(responses[5]["result"]["isError"])

            handoff_path = home / ".agents" / "memory" / "HANDOFF.md"
            handoff_txt = handoff_path.read_text(encoding="utf-8")
            self.assertIn("### Billing", handoff_txt)
            self.assertIn("[redacted]", handoff_txt)
            self.assertNotIn("sk-ant-", handoff_txt)

            # Updating an existing project must not swallow a following ## heading
            handoff_path.write_text(handoff_txt.rstrip("\n") + "\n\n## Notes\n- Keep me intact\n", encoding="utf-8")
            sh.save_handoff(home, project="Billing", summary="Deployed webhook fix")
            updated_txt = handoff_path.read_text(encoding="utf-8")
            self.assertIn("Deployed webhook fix", updated_txt)
            self.assertIn("## Notes\n- Keep me intact", updated_txt)

    def test_context_search_read_redaction_privacy_and_containment(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            home = tmp / "home"
            ctx = home / ".agents" / "context"
            (ctx / "projects").mkdir(parents=True)
            (ctx / "Private").mkdir(parents=True)
            (ctx / ".obsidian").mkdir(parents=True)

            (ctx / "INDEX.md").write_text("# Context Index\n- [about.md](about.md)\n", encoding="utf-8")
            (ctx / "about.md").write_text("# About\nBuilding B2B growth automation tools.\n", encoding="utf-8")
            (ctx / "decisions.md").write_text(
                "# Settled Decisions\n\n## 2026-04-01: Stay on Postgres\nWe kept Postgres and avoided key "
                + "sk-" + "ant-1234567890abcdef1234.\n",
                encoding="utf-8",
            )
            (ctx / "projects" / "billing.md").write_text(
                "# Billing Service\n\nUses Stripe webhooks with Postgres ledger.\n", encoding="utf-8"
            )
            (ctx / "Private" / "diary.md").write_text("# Diary\nPostgres secret thoughts.\n", encoding="utf-8")
            (ctx / ".obsidian" / "workspace.md").write_text("# Hidden\nPostgres.\n", encoding="utf-8")
            (ctx / ".env").write_text("DATABASE_PASSWORD=should_never_read\n", encoding="utf-8")

            outside = tmp / "outside.md"
            outside.write_text("# Outside\nShould never be read via symlink.\n", encoding="utf-8")
            (ctx / "escape.md").symlink_to(outside)

            # Empty query lists key files with INDEX/about/decisions first, excluding Private, hidden, and symlink escape
            listed = sh.search_context(home, "")
            paths = [r["path"] for r in listed["results"]]
            self.assertEqual(paths[:3], ["INDEX.md", "about.md", "decisions.md"])
            self.assertIn("projects/billing.md", paths)
            self.assertNotIn("Private/diary.md", paths)
            self.assertNotIn(".obsidian/workspace.md", paths)
            self.assertNotIn("escape.md", paths)

            # Keyword search ranks billing.md and redacts secrets in excerpts
            hits = sh.search_context(home, "Postgres Stripe webhooks")
            self.assertEqual(hits["results"][0]["path"], "projects/billing.md")
            dec_hits = sh.search_context(home, "Settled Postgres")
            dec_entry = next(r for r in dec_hits["results"] if r["path"] == "decisions.md")
            self.assertNotIn("1234567890abcdef", dec_entry["excerpt"])

            # context_read redacts secrets and blocks traversal, non-.md, Private, and symlink escapes
            doc = sh.read_context_file(home, "decisions.md")
            assert doc is not None
            self.assertIn("[redacted]", doc["content"])
            self.assertNotIn("1234567890abcdef", doc["content"])

            for bad in ("../outside.md", "/etc/passwd", ".env", "Private/diary.md", "escape.md", ".obsidian/workspace.md"):
                self.assertIsNone(sh.read_context_file(home, bad), f"Should have rejected {bad}")

            # Custom context folder via ~/.agents/context.json works through stdio MCP
            custom_vault = tmp / "my-notes"
            custom_vault.mkdir()
            (custom_vault / "roadmap.md").write_text("# Q3 Roadmap\nLaunch public starter kit.\n", encoding="utf-8")
            (home / ".agents" / "context.json").write_text(json.dumps({"path": str(custom_vault)}), encoding="utf-8")

            reqs = [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "context_search", "arguments": {"query": "roadmap"}}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "context_read", "arguments": {"path": "roadmap.md"}}}),
            ]
            out = io.BytesIO()
            sh.serve_stdio(home, inp=io.BytesIO(("\n".join(reqs) + "\n").encode("utf-8")), out=out)
            resps = [json.loads(line) for line in out.getvalue().decode("utf-8").splitlines()]
            self.assertFalse(resps[0]["result"]["isError"])
            self.assertIn("roadmap.md", resps[0]["result"]["content"][0]["text"])
            self.assertFalse(resps[1]["result"]["isError"])
            self.assertIn("Launch public starter kit.", resps[1]["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
