#!/usr/bin/env python3
"""Deterministic read-only audit of shared multi-agent memory, instructions, and skills."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

# Practical heuristic ceiling for combined SKILL.md YAML frontmatter before harnesses evict descriptions.
SKILL_BUDGET_WARN_BYTES = 50_000
MEMORY_LINE_LIMIT = 60
MEMORY_BYTE_LIMIT = 4_096
MCP_NAME = "session-handoff"


def _extract_frontmatter(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""
    text = text.replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    return m.group(1) if m else ""


def _parse_index_links(index_path: Path) -> set[str]:
    if not index_path.is_file():
        return set()
    text = index_path.read_text(encoding="utf-8", errors="ignore")
    refs: set[str] = set()
    for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
        raw = m.group(1).strip().split("#", 1)[0].strip()
        if not raw.endswith(".md"):
            continue
        if raw.startswith(("http://", "https://", "/", "~")):
            continue
        refs.add(raw.removeprefix("./"))
    for m in re.finditer(r"\[\[([^\]]+)\]\]", text):
        target = m.group(1).split("|", 1)[0].split("#", 1)[0].strip()
        if not target:
            continue
        if not target.endswith(".md"):
            target += ".md"
        refs.add(target.removeprefix("./"))
    return refs


def _safe_load_json_dict(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return {}
        loaded = json.loads(raw)
        return loaded if isinstance(loaded, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _latest_numbered_sqlite(directory: Path, prefix: str) -> Path | None:
    if not directory.is_dir():
        return None
    dbs = [p for p in directory.glob(f"{prefix}_*.sqlite") if p.is_file()]
    if not dbs:
        return None

    def _sort_key(p: Path) -> tuple[int, float]:
        m = re.search(rf"{re.escape(prefix)}_(\d+)\.sqlite$", p.name)
        num = int(m.group(1)) if m else -1
        try:
            mt = p.stat().st_mtime
        except OSError:
            mt = 0.0
        return (num, mt)

    dbs.sort(key=_sort_key, reverse=True)
    return dbs[0]


def _antigravity_enabled_plugins(gemini_config_dir: Path) -> list[Path]:
    plugins_dir = gemini_config_dir / "plugins"
    if not plugins_dir.is_dir():
        return []
    cfg = _safe_load_json_dict(gemini_config_dir / "config.json") or {}
    plugin_states = cfg.get("plugins") if isinstance(cfg.get("plugins"), dict) else {}
    active: list[Path] = []
    for pdir in sorted(plugins_dir.iterdir()):
        if not pdir.is_dir() or pdir.name.startswith("."):
            continue
        manifest_path = pdir / "plugin.json"
        manifest = _safe_load_json_dict(manifest_path)
        if manifest is None:
            continue
        state = plugin_states.get(pdir.name)
        if isinstance(state, dict) and "enabled" in state:
            if state["enabled"] is False:
                continue
        elif manifest.get("disabled") is True:
            continue
        active.append(pdir)
    return active


def audit_shared_memory(memory_dir: Path) -> dict[str, Any]:
    index_path = memory_dir / "INDEX.md"
    if not memory_dir.is_dir():
        return {
            "exists": False,
            "path": str(memory_dir),
            "index_exists": False,
            "file_count": 0,
            "total_bytes": 0,
            "files": [],
            "oversized": [],
            "orphans": [],
            "broken_links": [],
            "broken_symlinks": [],
        }

    indexed = _parse_index_links(index_path)
    files: list[dict[str, Any]] = []
    oversized: list[dict[str, Any]] = []
    broken_symlinks: list[str] = []
    disk_rel_paths: set[str] = set()

    for p in sorted(memory_dir.rglob("*.md")):
        rel_parts = p.relative_to(memory_dir).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        rel = p.relative_to(memory_dir).as_posix()
        if p.is_symlink() and not p.exists():
            broken_symlinks.append(rel)
            continue
        if not p.is_file():
            continue
        lines = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
        size = p.stat().st_size
        entry = {"path": rel, "lines": lines, "bytes": size}
        files.append(entry)
        if rel != "INDEX.md":
            disk_rel_paths.add(rel)
            if lines > MEMORY_LINE_LIMIT or size > MEMORY_BYTE_LIMIT:
                oversized.append(entry)

    orphans = sorted(disk_rel_paths - indexed)
    broken_links = sorted(ref for ref in indexed if ref != "INDEX.md" and not (memory_dir / ref).is_file())
    return {
        "exists": True,
        "path": str(memory_dir),
        "index_exists": index_path.is_file(),
        "file_count": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "files": files,
        "oversized": oversized,
        "orphans": orphans,
        "broken_links": broken_links,
        "broken_symlinks": sorted(broken_symlinks),
    }


def resolve_context_dir(home: Path) -> tuple[Path, bool]:
    cfg_path = home / ".agents" / "context.json"
    if cfg_path.is_file():
        data = _safe_load_json_dict(cfg_path)
        if data and isinstance(data.get("path"), str) and data["path"].strip():
            p = Path(data["path"].strip()).expanduser()
            return (p if p.is_absolute() else (home / p)), True
    return home / ".agents" / "context", False


def audit_context(home: Path) -> dict[str, Any]:
    ctx_dir, is_custom = resolve_context_dir(home)
    if not ctx_dir.is_dir():
        return {
            "exists": False,
            "is_custom": is_custom,
            "path": str(ctx_dir),
            "index_exists": False,
            "file_count": 0,
            "total_bytes": 0,
            "broken_symlinks": [],
        }

    file_count = 0
    total_bytes = 0
    broken_symlinks: list[str] = []
    ignored_dirs = {"node_modules", "__pycache__", "private"}
    for p in sorted(ctx_dir.rglob("*.md")):
        rel_parts = p.relative_to(ctx_dir).parts
        if any(part.startswith(".") or part.casefold() in ignored_dirs for part in rel_parts[:-1]):
            continue
        if rel_parts[-1].startswith("."):
            continue
        rel = p.relative_to(ctx_dir).as_posix()
        if p.is_symlink() and not p.exists():
            broken_symlinks.append(rel)
            continue
        if not p.is_file():
            continue
        file_count += 1
        try:
            total_bytes += p.stat().st_size
        except OSError:
            pass
    return {
        "exists": True,
        "is_custom": is_custom,
        "path": str(ctx_dir),
        "index_exists": (ctx_dir / "INDEX.md").is_file(),
        "file_count": file_count,
        "total_bytes": total_bytes,
        "broken_symlinks": sorted(broken_symlinks),
    }


def audit_private_memories(home: Path) -> dict[str, Any]:
    claude_projects = home / ".claude" / "projects"
    claude_dirs: list[dict[str, Any]] = []
    total_claude_files = 0
    total_claude_bytes = 0
    if claude_projects.is_dir():
        for proj in sorted(claude_projects.iterdir()):
            mdir = proj / "memory"
            if not mdir.is_dir():
                continue
            mem_files = [
                p
                for p in mdir.rglob("*")
                if p.is_file() and not any(part.startswith(".") for part in p.relative_to(mdir).parts)
            ]
            if not mem_files:
                continue
            sz = sum(p.stat().st_size for p in mem_files)
            total_claude_files += len(mem_files)
            total_claude_bytes += sz
            claude_dirs.append({"project": proj.name, "files": len(mem_files), "bytes": sz})

    settings_path = home / ".claude" / "settings.json"
    auto_memory_enabled: Any = "unset (defaults true)"
    if settings_path.is_file():
        data = _safe_load_json_dict(settings_path)
        if data is None:
            auto_memory_enabled = "parse_error"
        elif "autoMemoryEnabled" in data:
            auto_memory_enabled = data["autoMemoryEnabled"]

    codex_db = _latest_numbered_sqlite(home / ".codex", "memories")
    codex_rows = 0
    codex_db_exists = codex_db is not None
    if codex_db is not None:
        try:
            conn = sqlite3.connect(codex_db.as_uri() + "?mode=ro&immutable=1", uri=True)
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "stage1_outputs" in tables:
                codex_rows = cur.execute("SELECT count(*) FROM stage1_outputs").fetchone()[0]
            conn.close()
        except sqlite3.Error:
            codex_rows = -1

    return {
        "claude_auto_memory_enabled": auto_memory_enabled,
        "claude_memory_files": total_claude_files,
        "claude_memory_bytes": total_claude_bytes,
        "claude_memory_dirs": sorted(claude_dirs, key=lambda d: -d["files"]),
        "codex_db_exists": codex_db_exists,
        "codex_stage1_rows": codex_rows,
    }


def audit_skills(home: Path) -> dict[str, Any]:
    claude_skills = home / ".claude" / "skills"
    agents_skills = home / ".agents" / "skills"
    codex_skills = home / ".codex" / "skills"

    broken_symlinks: list[str] = []
    skill_rows: list[dict[str, Any]] = []

    def scan_dir(root: Path) -> set[str]:
        found: set[str] = set()
        if not root.is_dir():
            return found
        for entry in sorted(root.iterdir()):
            if entry.name.startswith("."):
                continue
            if entry.is_symlink() and not entry.exists():
                broken_symlinks.append(str(entry))
                continue
            if entry.is_dir() and (entry / "SKILL.md").is_file():
                found.add(entry.name)
        return found

    claude_set = scan_dir(claude_skills)
    agents_set = scan_dir(agents_skills)
    codex_set = scan_dir(codex_skills)

    measure_root = claude_skills if claude_set else agents_skills
    measure_set = claude_set if claude_set else agents_set
    for name in sorted(measure_set):
        fm = _extract_frontmatter(measure_root / name / "SKILL.md")
        skill_rows.append({"name": name, "frontmatter_bytes": len(fm.encode("utf-8"))})

    total_fm_bytes = sum(r["frontmatter_bytes"] for r in skill_rows)
    claude_only = sorted(n for n in (claude_set - agents_set) if n not in codex_set)
    agents_only = sorted(agents_set - claude_set)
    heaviest = sorted(skill_rows, key=lambda r: -r["frontmatter_bytes"])[:10]

    return {
        "claude_skill_count": len(claude_set),
        "agents_skill_count": len(agents_set),
        "codex_skill_count": len(codex_set),
        "total_frontmatter_bytes": total_fm_bytes,
        "budget_warning": total_fm_bytes > SKILL_BUDGET_WARN_BYTES,
        "budget_warn_threshold": SKILL_BUDGET_WARN_BYTES,
        "heaviest_skills": heaviest,
        "claude_only_missing_in_codex": claude_only,
        "agents_only_missing_in_claude": agents_only,
        "broken_symlinks": broken_symlinks,
    }


def audit_instructions(home: Path) -> dict[str, Any]:
    central_agents = home / ".agents" / "AGENTS.md"
    global_claude = home / ".claude" / "CLAUDE.md"
    codex_agents = home / ".codex" / "AGENTS.md"
    gemini_cfg = home / ".gemini" / "config"
    agy_skills_json = gemini_cfg / "skills.json"

    if central_agents.is_file():
        canonical = central_agents
        canonical_label = "~/.agents/AGENTS.md"
    elif global_claude.is_file():
        canonical = global_claude
        canonical_label = "~/.claude/CLAUDE.md"
    else:
        canonical = central_agents
        canonical_label = "~/.agents/AGENTS.md"

    canonical_exists = canonical.is_file()
    canonical_resolved = canonical.resolve() if canonical_exists else None

    claude_ok = bool(canonical_resolved and global_claude.exists() and global_claude.resolve() == canonical_resolved)
    codex_ok = bool(canonical_resolved and codex_agents.exists() and codex_agents.resolve() == canonical_resolved)

    stray_home_instructions = [
        name for name in ("AGENTS.md", "CLAUDE.md") if (home / name).exists() or (home / name).is_symlink()
    ]

    agy_skills_ok = False
    skills_data = _safe_load_json_dict(agy_skills_json)
    if skills_data and isinstance(skills_data.get("entries"), list):
        want_paths = {str(home / ".claude" / "skills"), str(home / ".agents" / "skills"), "~/.claude/skills", "~/.agents/skills"}
        agy_skills_ok = any(isinstance(e, dict) and e.get("path") in want_paths for e in skills_data["entries"])

    # Antigravity global rule: check enabled plugins (with plugin.json) or global GEMINI.md / AGENTS.md
    rule_targets = {str(canonical)}
    if canonical_resolved:
        rule_targets.add(str(canonical_resolved))
    if claude_ok:
        rule_targets.add(str(global_claude))

    def _mentions_canonical(text: str) -> bool:
        return any(t in text for t in rule_targets)

    agy_rule_ok = False
    for direct in (gemini_cfg / "GEMINI.md", gemini_cfg / "AGENTS.md"):
        if direct.is_file() and _mentions_canonical(direct.read_text(encoding="utf-8", errors="ignore")):
            agy_rule_ok = True
    enabled_plugins = _antigravity_enabled_plugins(gemini_cfg)
    if not agy_rule_ok:
        for pdir in enabled_plugins:
            rdir = pdir / "rules"
            if not rdir.is_dir():
                continue
            for rfile in rdir.glob("*.md"):
                if rfile.is_file() and _mentions_canonical(rfile.read_text(encoding="utf-8", errors="ignore")):
                    agy_rule_ok = True
                    break
            if agy_rule_ok:
                break

    mcp_script = home / ".agents" / "mcp" / "session_handoff.py"

    t3_settings = home / ".t3" / "userdata" / "settings.json"
    t3_data = _safe_load_json_dict(t3_settings)
    t3_srv = (t3_data.get("mcpServers") or {}).get(MCP_NAME) if t3_data and isinstance(t3_data.get("mcpServers"), dict) else None
    t3_has_mcp = isinstance(t3_srv, dict) and t3_srv.get("enabled", True) is not False

    claude_json = home / ".claude.json"
    cj_data = _safe_load_json_dict(claude_json)
    claude_cli_has_mcp = bool(cj_data and isinstance(cj_data.get("mcpServers"), dict) and MCP_NAME in cj_data["mcpServers"])

    codex_cfg = home / ".codex" / "config.toml"
    codex_has_mcp = False
    if codex_cfg.is_file():
        toml_txt = codex_cfg.read_text(encoding="utf-8", errors="ignore")
        codex_has_mcp = bool(
            re.search(
                rf'(?m)^[ \t]*\[mcp_servers\.(?:{re.escape(MCP_NAME)}|"{re.escape(MCP_NAME)}")\][ \t]*(?:#.*)?$',
                toml_txt,
            )
            or re.search(rf'(?m)^[ \t]*mcp_servers\.(?:{re.escape(MCP_NAME)}|"{re.escape(MCP_NAME)}")[ \t]*=', toml_txt)
        )

    agy_has_mcp = False
    global_agy_mcp = _safe_load_json_dict(gemini_cfg / "mcp_config.json")
    if global_agy_mcp and isinstance(global_agy_mcp.get("mcpServers"), dict) and MCP_NAME in global_agy_mcp["mcpServers"]:
        agy_has_mcp = True
    if not agy_has_mcp:
        for pdir in enabled_plugins:
            pmcp = _safe_load_json_dict(pdir / "mcp_config.json")
            if pmcp and isinstance(pmcp.get("mcpServers"), dict) and MCP_NAME in pmcp["mcpServers"]:
                agy_has_mcp = True
                break

    canonical_lines = len(canonical.read_text(encoding="utf-8", errors="ignore").splitlines()) if canonical_exists else 0
    canonical_bytes = canonical.stat().st_size if canonical_exists else 0

    return {
        "canonical_path": str(canonical),
        "canonical_label": canonical_label,
        "canonical_exists": canonical_exists,
        "canonical_lines": canonical_lines,
        "canonical_bytes": canonical_bytes,
        "agents_md_exists": central_agents.is_file(),
        "claude_md_exists": global_claude.is_file(),
        "claude_md_links_to_canonical": claude_ok,
        "t3_dir_exists": (home / ".t3").is_dir(),
        "t3_settings_exists": t3_settings.is_file(),
        "claude_dir_exists": (home / ".claude").is_dir(),
        "codex_dir_exists": (home / ".codex").is_dir(),
        "codex_agents_links_to_canonical": codex_ok,
        "antigravity_dir_exists": (home / ".gemini").is_dir(),
        "antigravity_rule_includes_canonical": agy_rule_ok,
        "antigravity_skills_json_configured": agy_skills_ok,
        "session_handoff_installed": mcp_script.is_file(),
        "session_handoff_t3": t3_has_mcp,
        "session_handoff_claude_cli": claude_cli_has_mcp,
        "session_handoff_codex": codex_has_mcp,
        "session_handoff_antigravity": agy_has_mcp,
        "stray_home_instructions": stray_home_instructions,
    }


def collect_issues(report: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    sm = report["shared_memory"]
    if not sm["exists"]:
        issues.append(f"Shared memory directory missing: {sm['path']}")
    else:
        if not sm["index_exists"]:
            issues.append("Shared memory INDEX.md is missing")
        if sm["oversized"]:
            issues.append(f"{len(sm['oversized'])} oversized memory file(s)")
        if sm["orphans"]:
            issues.append(f"{len(sm['orphans'])} unindexed orphan memory file(s)")
        if sm["broken_links"]:
            issues.append(f"{len(sm['broken_links'])} broken INDEX.md link(s)")
        if sm["broken_symlinks"]:
            issues.append(f"{len(sm['broken_symlinks'])} broken memory symlink(s)")

    ctx = report.get("context") or {}
    if ctx.get("is_custom") and not ctx.get("exists"):
        issues.append(f"Configured context directory missing: {ctx.get('path')}")
    if ctx.get("broken_symlinks"):
        issues.append(f"{len(ctx['broken_symlinks'])} broken context symlink(s)")

    sk = report["skills"]
    if sk["budget_warning"]:
        issues.append(f"Skill frontmatter budget exceeded ({sk['total_frontmatter_bytes']:,} > {sk['budget_warn_threshold']:,} bytes)")
    if sk["broken_symlinks"]:
        issues.append(f"{len(sk['broken_symlinks'])} broken skill symlink(s)")
    if sk["claude_only_missing_in_codex"]:
        issues.append(f"{len(sk['claude_only_missing_in_codex'])} skill(s) in Claude missing in ~/.agents/skills")
    if sk["agents_only_missing_in_claude"]:
        issues.append(f"{len(sk['agents_only_missing_in_claude'])} skill(s) in ~/.agents/skills missing in Claude")

    ins = report["instructions"]
    if not ins["canonical_exists"]:
        issues.append("Global instructions file (~/.agents/AGENTS.md) is missing")
    elif ins["claude_dir_exists"] and not ins["claude_md_links_to_canonical"]:
        issues.append(f"~/.claude/CLAUDE.md does not link to {ins['canonical_label']}")
    if ins["codex_dir_exists"] and not ins["codex_agents_links_to_canonical"]:
        issues.append(f"~/.codex/AGENTS.md does not link to {ins['canonical_label']}")
    if ins["antigravity_dir_exists"] and not ins["antigravity_rule_includes_canonical"]:
        issues.append(f"Antigravity global rule does not include {ins['canonical_label']}")
    if ins["antigravity_dir_exists"] and not ins["antigravity_skills_json_configured"]:
        issues.append("Antigravity skills.json is not configured")
    if ins["session_handoff_installed"]:
        if ins.get("t3_settings_exists") and not ins["session_handoff_t3"]:
            issues.append("session-handoff MCP is installed but not registered in T3 Code settings.json")
        if ins["codex_dir_exists"] and not ins["session_handoff_codex"]:
            issues.append("session-handoff MCP is installed but not registered in ~/.codex/config.toml")
        if ins["antigravity_dir_exists"] and not ins["session_handoff_antigravity"]:
            issues.append("session-handoff MCP is installed but not registered in Antigravity mcp_config.json")
    if ins["stray_home_instructions"]:
        issues.append(f"Stray home-root instruction files: {', '.join(ins['stray_home_instructions'])}")
    return issues


def run_audit(home: Path, memory_dir: Path | None = None) -> dict[str, Any]:
    mem = memory_dir or (home / ".agents" / "memory")
    report: dict[str, Any] = {
        "shared_memory": audit_shared_memory(mem),
        "context": audit_context(home),
        "private_memories": audit_private_memories(home),
        "skills": audit_skills(home),
        "instructions": audit_instructions(home),
    }
    report["issues"] = collect_issues(report)
    return report


def format_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = ["# Multi-Agent Stack Audit", ""]

    sm = report["shared_memory"]
    lines.append("## Shared Operational Memory")
    if not sm["exists"]:
        lines.append(f"- Missing directory: `{sm['path']}`")
    else:
        lines.append(f"- Path: `{sm['path']}` ({sm['file_count']} files, {sm['total_bytes']:,} bytes, INDEX.md={'ok' if sm['index_exists'] else 'MISSING'})")
        if sm["oversized"]:
            items = ", ".join(f"{f['path']} ({f['lines']} lines, {f['bytes']} bytes)" for f in sm["oversized"])
            lines.append(f"- Oversized (> {MEMORY_LINE_LIMIT} lines or > {MEMORY_BYTE_LIMIT} bytes): {items}")
        if sm["orphans"]:
            lines.append(f"- Unindexed orphans: {', '.join(sm['orphans'])}")
        if sm["broken_links"]:
            lines.append(f"- Broken INDEX links: {', '.join(sm['broken_links'])}")
        if sm["broken_symlinks"]:
            lines.append(f"- Broken symlinks: {', '.join(sm['broken_symlinks'])}")
        if not sm["oversized"] and not sm["orphans"] and not sm["broken_links"] and not sm["broken_symlinks"]:
            lines.append("- Clean: no oversized files, orphans, broken links, or dangling symlinks")

    ctx = report.get("context") or {}
    lines.extend(["", "## Shared Context (Reference Knowledge)"])
    if not ctx.get("exists"):
        tag = "MISSING (configured in ~/.agents/context.json)" if ctx.get("is_custom") else "not configured"
        lines.append(f"- Path: `{ctx.get('path', '')}` ({tag})")
    else:
        src_kind = "custom folder" if ctx.get("is_custom") else "default folder"
        idx_lbl = "INDEX.md=ok" if ctx.get("index_exists") else "INDEX.md=none"
        lines.append(f"- Path: `{ctx['path']}` ({src_kind}, {ctx['file_count']} Markdown files, {ctx['total_bytes']:,} bytes, {idx_lbl})")
        if ctx.get("broken_symlinks"):
            lines.append(f"- Broken symlinks: {', '.join(ctx['broken_symlinks'])}")

    pm = report["private_memories"]
    lines.extend(["", "## Harness-Private Memory Leaks"])
    lines.append(f"- Claude `autoMemoryEnabled`: `{pm['claude_auto_memory_enabled']}`")
    lines.append(f"- Claude auto-memory files: {pm['claude_memory_files']} ({pm['claude_memory_bytes']:,} bytes across {len(pm['claude_memory_dirs'])} project dirs)")
    for d in pm["claude_memory_dirs"]:
        lines.append(f"  - `{d['project']}`: {d['files']} files ({d['bytes']:,} bytes)")
    lines.append(f"- Codex memories SQLite rows (`stage1_outputs`): {pm['codex_stage1_rows']} (db_exists={pm['codex_db_exists']})")

    ctx = report.get("context") or {}
    if ctx.get("is_custom") and not ctx.get("exists"):
        issues.append(f"Configured context directory missing: {ctx.get('path')}")
    if ctx.get("broken_symlinks"):
        issues.append(f"{len(ctx['broken_symlinks'])} broken context symlink(s)")

    sk = report["skills"]
    lines.extend(["", "## Skills Budget and Cross-Harness Parity"])
    status = "WARNING (> 50 KB frontmatter)" if sk["budget_warning"] else "OK"
    lines.append(f"- Claude/Antigravity (`~/.claude/skills`): {sk['claude_skill_count']} skills, {sk['total_frontmatter_bytes']:,} frontmatter bytes [{status}]")
    lines.append(f"- Shared/Codex (`~/.agents/skills`): {sk['agents_skill_count']} skills; `~/.codex/skills`: {sk['codex_skill_count']}")
    if sk["claude_only_missing_in_codex"]:
        lines.append(f"- In Claude only (missing in `~/.agents/skills`): {', '.join(sk['claude_only_missing_in_codex'])}")
    if sk["agents_only_missing_in_claude"]:
        lines.append(f"- In `~/.agents/skills` only (missing in `~/.claude/skills`): {', '.join(sk['agents_only_missing_in_claude'])}")
    if sk["broken_symlinks"]:
        lines.append(f"- Broken symlinks: {', '.join(sk['broken_symlinks'])}")
    if sk["heaviest_skills"]:
        lines.append("- Heaviest skill descriptions:")
        for r in sk["heaviest_skills"][:6]:
            lines.append(f"  - `{r['name']}`: {r['frontmatter_bytes']} bytes")

    ins = report["instructions"]
    lines.extend(["", "## Global Instructions Wiring"])
    claude_status = "ok" if ins["claude_md_links_to_canonical"] else ("NOT LINKED" if ins["claude_dir_exists"] else "not installed")
    codex_status = "ok" if ins["codex_agents_links_to_canonical"] else ("NOT LINKED" if ins["codex_dir_exists"] else "not installed")
    agy_rule_status = "ok" if ins["antigravity_rule_includes_canonical"] else ("MISSING" if ins["antigravity_dir_exists"] else "not installed")
    agy_skills_status = "ok" if ins["antigravity_skills_json_configured"] else ("MISSING" if ins["antigravity_dir_exists"] else "not installed")
    lines.append(
        f"- Canonical (`{ins['canonical_label']}`): {ins['canonical_lines']} lines ({ins['canonical_bytes']:,} bytes) | "
        f"Claude={claude_status} | Codex={codex_status} | Antigravity rule={agy_rule_status} | Antigravity skills={agy_skills_status}"
    )
    lines.append(
        f"- `session-handoff` MCP: script={'ok' if ins['session_handoff_installed'] else 'not installed'} | "
        f"T3={'ok' if ins['session_handoff_t3'] else 'unset'} | "
        f"Claude CLI={'ok' if ins['session_handoff_claude_cli'] else 'unset'} | "
        f"Codex={'ok' if ins['session_handoff_codex'] else 'unset'} | "
        f"Antigravity={'ok' if ins['session_handoff_antigravity'] else 'unset'}"
    )
    if ins["stray_home_instructions"]:
        lines.append(f"- WARNING stray home-root files (can load stale rules): {', '.join('~/' + n for n in ins['stray_home_instructions'])}")

    issues = report.get("issues") or []
    lines.extend(["", f"## Summary: {len(issues)} issue(s) found"])
    for item in issues:
        lines.append(f"- {item}")

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit shared agent memory, instructions, and skills.")
    parser.add_argument("--home", type=Path, default=Path.home(), help="Home directory to inspect (default: ~)")
    parser.add_argument("--memory-dir", type=Path, default=None, help="Override shared memory directory")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of Markdown")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if any issue is found")
    args = parser.parse_args(argv)

    report = run_audit(args.home.expanduser(), args.memory_dir.expanduser() if args.memory_dir else None)
    if args.json:
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(format_markdown(report))
    return 1 if (args.strict and report["issues"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
