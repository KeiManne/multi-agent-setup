#!/usr/bin/env python3
"""Safe, idempotent installer for shared multi-agent instructions, skills, memory, and session handoff MCP."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

MARKER_START = "<!-- multi-agent:start -->"
MARKER_END = "<!-- multi-agent:end -->"
REPO_ROOT = Path(__file__).resolve().parent.parent
MCP_NAME = "session-handoff"
AGY_PLUGIN_NAME = "multi-agent"
T3_RECOMMENDED_DEFAULTS: dict[str, Any] = {
    "mcpGatewayEnabled": True,
    "defaultRuntimeMode": "auto",
    "idleCompaction": "onReturn",
    "sidebarAutoSettleOnMerge": False,
}

sys.path.insert(0, str(REPO_ROOT / "skills" / "meditate" / "scripts"))
import audit as stack_audit  # noqa: E402


def _python_bin() -> str:
    return "/usr/bin/python3" if Path("/usr/bin/python3").is_file() else sys.executable


def _extract_marked_block(text: str) -> str:
    m = re.search(rf"{re.escape(MARKER_START)}.*?{re.escape(MARKER_END)}", text, re.S)
    if not m:
        raise ValueError("Template missing multi-agent markers")
    return m.group(0)


def _merge_instructions(existing: str | None, template_text: str, label: str = "~/.agents/AGENTS.md") -> tuple[str, str]:
    """Return (new_content, action_description)."""
    if existing is None:
        return template_text, "create"
    has_start = MARKER_START in existing
    has_end = MARKER_END in existing
    if has_start != has_end:
        raise RuntimeError(
            f"Found unmatched marker ({MARKER_START} / {MARKER_END}) in {label}; fix the marker pair before re-running."
        )
    block = _extract_marked_block(template_text)
    if has_start and has_end:
        if existing.index(MARKER_START) > existing.index(MARKER_END):
            raise RuntimeError(f"Found reversed multi-agent markers in {label}; fix them before re-running.")
        updated = re.sub(
            rf"{re.escape(MARKER_START)}.*?{re.escape(MARKER_END)}",
            lambda _: block,
            existing,
            count=1,
            flags=re.S,
        )
        if updated == existing:
            return existing, "unchanged"
        return updated, "update_block"
    return existing.rstrip("\n") + "\n\n" + block + "\n", "append_block"


def _dirs_identical(a: Path, b: Path) -> bool:
    if not (a.is_dir() and b.is_dir()):
        return False
    a_files = sorted(p.relative_to(a).as_posix() for p in a.rglob("*") if p.is_file())
    b_files = sorted(p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file())
    if a_files != b_files:
        return False
    return all((a / rel).read_bytes() == (b / rel).read_bytes() for rel in a_files)


def _ensure_backup_dir(backup_dir: Path) -> None:
    backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(backup_dir.parent, 0o700)
    os.chmod(backup_dir, 0o700)


def _backup_file(src: Path, backup_dir: Path, home: Path) -> Path:
    _ensure_backup_dir(backup_dir)
    try:
        rel = src.relative_to(home)
    except ValueError:
        rel = Path(src.name)
    dst = backup_dir / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def _write_text_atomic(path: Path, text: str) -> None:
    """Atomically write text while preserving symlinks (write through realpath) and existing file mode."""
    target = Path(os.path.realpath(path)) if path.is_symlink() else path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.{os.getpid()}.tmp"
    existed = target.exists()
    try:
        tmp.write_text(text, encoding="utf-8")
        if existed:
            shutil.copymode(target, tmp)
        os.replace(tmp, target)
    except BaseException:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    _write_text_atomic(path, json.dumps(data, indent=2) + "\n")


def _load_json_dict(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Refusing to overwrite invalid JSON in {path}: {exc}") from exc
    if not isinstance(loaded, dict):
        raise RuntimeError(f"Expected JSON object in {path}, found {type(loaded).__name__}")
    return loaded


def _upsert_codex_toml_mcp(existing: str, server_name: str, command: str, args: list[str]) -> tuple[str, bool]:
    """Insert or update [mcp_servers.<name>] in Codex config.toml while preserving comments, extra keys, and CRLF."""
    crlf = "\r\n" in existing
    norm = existing.replace("\r\n", "\n")
    esc = re.escape(server_name)

    # Refuse inline-table syntax (either root dotted key or key under [mcp_servers]) rather than emitting a duplicate table
    if re.search(rf'(?m)^[ \t]*mcp_servers\.(?:{esc}|"{esc}")[ \t]*=', norm):
        raise RuntimeError(
            f"Codex config already defines inline mcp_servers.{server_name}; update it manually instead of creating a duplicate table."
        )
    sec_mcp = re.search(r"(?m)^[ \t]*\[mcp_servers\][ \t]*(?:#.*)?$", norm)
    if sec_mcp:
        nl = norm.find("\n", sec_mcp.start())
        body_start = len(norm) if nl == -1 else nl + 1
        next_hdr = re.search(r"(?m)^[ \t]*\[", norm[body_start:])
        body_end = body_start + next_hdr.start() if next_hdr else len(norm)
        if re.search(rf'(?m)^[ \t]*(?:{esc}|"{esc}")[ \t]*=', norm[body_start:body_end]):
            raise RuntimeError(
                f"Codex config already defines {server_name} under [mcp_servers]; update it manually instead of creating a duplicate table."
            )

    args_lit = ", ".join(json.dumps(a) for a in args)
    cmd_line = f"command = {json.dumps(command)}\n"
    args_line = f"args = [{args_lit}]\n"

    header_re = re.compile(rf'(?m)^[ \t]*\[mcp_servers\.(?:{esc}|"{esc}")\][ \t]*(?:#.*)?$')
    m = header_re.search(norm)
    if m:
        nl_pos = norm.find("\n", m.start())
        header_end = len(norm) if nl_pos == -1 else nl_pos + 1
        header_line = norm[m.start() : header_end]
        if not header_line.endswith("\n"):
            header_line += "\n"

        next_m = re.search(r"(?m)^[ \t]*\[", norm[header_end:])
        sec_end = header_end + next_m.start() if next_m else len(norm)
        body_lines = norm[header_end:sec_end].splitlines(keepends=True)

        # Keep trailing blank lines and comments that precede the next section
        trailing: list[str] = []
        while body_lines and (body_lines[-1].strip() == "" or body_lines[-1].lstrip().startswith("#")):
            trailing.insert(0, body_lines.pop())

        def _array_closes_on_line(line_text: str) -> bool:
            in_str: str | None = None
            escaped = False
            for ch in line_text:
                if escaped:
                    escaped = False
                    continue
                if in_str == '"' and ch == "\\":
                    escaped = True
                    continue
                if in_str:
                    if ch == in_str:
                        in_str = None
                    continue
                if ch in ('"', "'"):
                    in_str = ch
                elif ch == "#":
                    break
                elif ch == "]":
                    return True
            return False

        new_body: list[str] = []
        saw_cmd = False
        saw_args = False
        i = 0
        while i < len(body_lines):
            ln = body_lines[i]
            if re.match(r"^\s*command\s*=", ln):
                new_body.append(cmd_line)
                saw_cmd = True
                i += 1
                continue
            if re.match(r"^\s*args\s*=", ln):
                new_body.append(args_line)
                saw_args = True
                if "[" in ln and not _array_closes_on_line(ln):
                    i += 1
                    while i < len(body_lines) and not _array_closes_on_line(body_lines[i]):
                        i += 1
                i += 1
                continue
            new_body.append(ln if ln.endswith("\n") else ln + "\n")
            i += 1

        if not saw_cmd:
            new_body.append(cmd_line)
        if not saw_args:
            new_body.append(args_line)

        if next_m and not any(t.strip() == "" for t in trailing):
            trailing.insert(0, "\n")

        updated_norm = norm[: m.start()] + header_line + "".join(new_body) + "".join(trailing) + norm[sec_end:]
        if updated_norm == norm:
            return existing, False
        return (updated_norm.replace("\n", "\r\n") if crlf else updated_norm), True

    block = f"[mcp_servers.{server_name}]\n{cmd_line}{args_line}"
    prefix = norm.rstrip("\n")
    updated_norm = (prefix + "\n\n" + block) if prefix else block
    return (updated_norm.replace("\n", "\r\n") if crlf else updated_norm), True


def inspect_machine(home: Path) -> dict[str, Any]:
    rep = stack_audit.run_audit(home)
    ins = rep["instructions"]
    pm = rep["private_memories"]
    sm = rep["shared_memory"]
    ctx = rep["context"]
    canonical_path = Path(ins["canonical_path"])
    has_block = canonical_path.is_file() and MARKER_START in canonical_path.read_text(encoding="utf-8", errors="ignore")
    return {
        "home": str(home),
        "harnesses_detected": {
            "t3_code": ins["t3_dir_exists"],
            "claude_code": ins["claude_dir_exists"],
            "codex": ins["codex_dir_exists"],
            "antigravity": ins["antigravity_dir_exists"],
        },
        "global_instructions": {
            "canonical": ins["canonical_label"],
            "exists": ins["canonical_exists"],
            "lines": ins["canonical_lines"],
            "has_multi_agent_block": has_block,
            "claude_linked": ins["claude_md_links_to_canonical"],
            "codex_linked": ins["codex_agents_links_to_canonical"],
            "antigravity_rule_present": ins["antigravity_rule_includes_canonical"],
        },
        "antigravity_skills_json_configured": ins["antigravity_skills_json_configured"],
        "shared_memory_exists": sm["index_exists"],
        "shared_context": {
            "path": ctx["path"],
            "exists": ctx["exists"],
            "is_custom": ctx["is_custom"],
            "file_count": ctx["file_count"],
        },
        "session_handoff_mcp": {
            "script_installed": ins["session_handoff_installed"],
            "registered_in_t3": ins["session_handoff_t3"],
            "registered_in_claude_cli": ins["session_handoff_claude_cli"],
            "registered_in_codex": ins["session_handoff_codex"],
            "registered_in_antigravity": ins["session_handoff_antigravity"],
        },
        "claude_auto_memory_enabled": pm["claude_auto_memory_enabled"],
        "claude_private_memory_files": pm["claude_memory_files"],
        "claude_private_memory_dirs": [f"{d['project']} ({d['files']})" for d in pm["claude_memory_dirs"]],
        "stray_home_instructions": ins["stray_home_instructions"],
    }


def run_setup(
    home: Path,
    *,
    apply: bool = False,
    wire_codex: bool | None = None,
    wire_antigravity: bool | None = None,
    wire_t3_mcp: bool = True,
    apply_t3_defaults: bool = False,
    include_session_handoff: bool = True,
    include_context: bool = True,
    context_dir: Path | None = None,
    include_adversarial_review: bool = False,
    disable_claude_automemory: bool = False,
    repo_root: Path = REPO_ROOT,
) -> list[str]:
    if wire_codex is None:
        wire_codex = (home / ".codex").is_dir()
    if wire_antigravity is None:
        wire_antigravity = (home / ".gemini").is_dir()

    agents_dir = home / ".agents"
    agents_md = agents_dir / "AGENTS.md"
    claude_dir = home / ".claude"
    claude_md = claude_dir / "CLAUDE.md"
    template_agents = (repo_root / "templates" / "AGENTS.md.tmpl").read_text(encoding="utf-8")
    dst_mcp = agents_dir / "mcp" / "session_handoff.py"
    py_cmd = _python_bin()
    py_args = ["-B", str(dst_mcp)]

    # Pre-flight validation: verify all existing configs and skill dirs before writing anything
    for sdir in (agents_dir / "skills", claude_dir / "skills"):
        if sdir.is_symlink() and not sdir.exists():
            raise RuntimeError(f"Found dangling symlink at {sdir}; fix or remove it before running setup.")
    if agents_md.is_symlink() and not agents_md.exists():
        raise RuntimeError(f"Found dangling symlink at {agents_md}; fix or remove it before running setup.")

    migrating_claude = False
    dotfiles_target: Path | None = None
    if agents_md.is_file():
        existing_instructions = agents_md.read_text(encoding="utf-8")
        new_instructions, instr_mode = _merge_instructions(existing_instructions, template_agents, str(agents_md))
    elif claude_md.is_symlink() and claude_md.is_file():
        dotfiles_target = claude_md.resolve()
        existing_instructions = claude_md.read_text(encoding="utf-8")
        new_instructions, instr_mode = _merge_instructions(existing_instructions, template_agents, str(claude_md))
    elif claude_md.is_file():
        migrating_claude = True
        existing_instructions = claude_md.read_text(encoding="utf-8")
        new_instructions, instr_mode = _merge_instructions(existing_instructions, template_agents, str(claude_md))
    else:
        new_instructions, instr_mode = _merge_instructions(None, template_agents, str(agents_md))

    agy_skills_json = home / ".gemini" / "config" / "skills.json"
    agy_skills_data: dict[str, Any] = {"entries": []}
    if wire_antigravity and agy_skills_json.is_file():
        agy_skills_data = _load_json_dict(agy_skills_json)

    t3_settings = home / ".t3" / "userdata" / "settings.json"
    t3_data: dict[str, Any] | None = None
    want_t3_settings = (include_session_handoff and wire_t3_mcp and t3_settings.is_file()) or (
        apply_t3_defaults and (t3_settings.is_file() or (home / ".t3").is_dir())
    )
    if want_t3_settings:
        t3_data = _load_json_dict(t3_settings) if t3_settings.is_file() else {}
        if "mcpServers" in t3_data and not isinstance(t3_data["mcpServers"], dict):
            raise RuntimeError(f"Expected mcpServers object in {t3_settings}")

    codex_cfg = home / ".codex" / "config.toml"
    new_toml = ""
    toml_changed = False
    if include_session_handoff and wire_codex:
        existing_toml = codex_cfg.read_text(encoding="utf-8") if codex_cfg.is_file() else ""
        new_toml, toml_changed = _upsert_codex_toml_mcp(existing_toml, MCP_NAME, py_cmd, py_args)

    agy_mcp = home / ".gemini" / "config" / "mcp_config.json"
    agy_mcp_data: dict[str, Any] = {}
    if include_session_handoff and wire_antigravity and agy_mcp.is_file():
        agy_mcp_data = _load_json_dict(agy_mcp)
        if "mcpServers" in agy_mcp_data and not isinstance(agy_mcp_data["mcpServers"], dict):
            raise RuntimeError(f"Expected mcpServers object in {agy_mcp}")

    claude_settings_path = claude_dir / "settings.json"
    claude_settings_data: dict[str, Any] = {}
    if disable_claude_automemory and claude_settings_path.is_file():
        claude_settings_data = _load_json_dict(claude_settings_path)

    ctx_cfg_path = home / ".agents" / "context.json"
    existing_ctx_cfg: dict[str, Any] = {}
    if include_context and ctx_cfg_path.is_file():
        existing_ctx_cfg = _load_json_dict(ctx_cfg_path)
    resolved_custom_ctx: Path | None = None
    if include_context and context_dir is not None:
        cand = context_dir.expanduser()
        if not cand.is_dir():
            raise RuntimeError(f"Context directory does not exist: {cand}")
        resolved_custom_ctx = cand.resolve()

    actions: list[str] = []
    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = home / ".agents" / "backups" / timestamp

    # 1. Canonical ~/.agents/AGENTS.md + ~/.claude/CLAUDE.md symlink
    if dotfiles_target is not None:
        actions.append(f"symlink {agents_md} -> {dotfiles_target}")
        if apply:
            agents_dir.mkdir(parents=True, exist_ok=True)
            os.symlink(dotfiles_target, agents_md)
        if instr_mode != "unchanged":
            actions.append(f"{instr_mode} {dotfiles_target} (via {agents_md})")
            if apply:
                _backup_file(dotfiles_target, backup_dir, home)
                _write_text_atomic(agents_md, new_instructions)
    elif migrating_claude:
        actions.append(f"migrate (backup) {claude_md} -> {agents_md} and symlink {claude_md} -> {agents_md}")
        if apply:
            agents_dir.mkdir(parents=True, exist_ok=True)
            _backup_file(claude_md, backup_dir, home)
            _write_text_atomic(agents_md, new_instructions)
            shutil.copymode(claude_md, agents_md)
            claude_md.unlink()
            os.symlink(agents_md, claude_md)
    else:
        if instr_mode != "unchanged":
            actions.append(f"{instr_mode} {agents_md}")
            if apply:
                agents_dir.mkdir(parents=True, exist_ok=True)
                if agents_md.is_file():
                    _backup_file(agents_md, backup_dir, home)
                _write_text_atomic(agents_md, new_instructions)

        claude_already_ok = claude_md.exists() and agents_md.exists() and claude_md.resolve() == agents_md.resolve()
        if not claude_already_ok:
            if claude_md.is_symlink():
                verb = "replace symlink"
            elif claude_md.is_file():
                verb = "replace (backup)"
            else:
                verb = "symlink"
            actions.append(f"{verb} {claude_md} -> {agents_md}")
            if apply:
                claude_dir.mkdir(parents=True, exist_ok=True)
                if claude_md.is_symlink():
                    claude_md.unlink()
                elif claude_md.is_file():
                    _backup_file(claude_md, backup_dir, home)
                    claude_md.unlink()
                os.symlink(agents_md, claude_md)

    # 2. Codex symlink ~/.codex/AGENTS.md -> ~/.agents/AGENTS.md
    if wire_codex:
        codex_dir = home / ".codex"
        codex_agents = codex_dir / "AGENTS.md"
        already_ok = codex_agents.exists() and agents_md.exists() and codex_agents.resolve() == agents_md.resolve()
        if not already_ok:
            if codex_agents.is_symlink():
                verb = "replace symlink"
            elif codex_agents.is_file():
                verb = "replace (backup)"
            else:
                verb = "symlink"
            actions.append(f"{verb} {codex_agents} -> {agents_md}")
            if apply:
                codex_dir.mkdir(parents=True, exist_ok=True)
                if codex_agents.is_symlink():
                    codex_agents.unlink()
                elif codex_agents.is_file():
                    _backup_file(codex_agents, backup_dir, home)
                    codex_agents.unlink()
                os.symlink(agents_md, codex_agents)

    # 3. Antigravity dedicated plugin (plugin.json + rules/AGENTS.md) + skills.json
    if wire_antigravity:
        gemini_cfg = home / ".gemini" / "config"
        agy_plugin_dir = gemini_cfg / "plugins" / AGY_PLUGIN_NAME
        # Skip adding our plugin if another enabled Antigravity rule already includes canonical instructions
        rule_targets = {str(agents_md), str(claude_md)}
        if agents_md.exists():
            rule_targets.add(str(agents_md.resolve()))
        other_rule_present = any(
            d.is_file() and any(t in d.read_text(encoding="utf-8", errors="ignore") for t in rule_targets)
            for d in (gemini_cfg / "GEMINI.md", gemini_cfg / "AGENTS.md")
        )
        if not other_rule_present:
            for pdir in stack_audit._antigravity_enabled_plugins(gemini_cfg):
                if pdir.name == AGY_PLUGIN_NAME:
                    continue
                rdir = pdir / "rules"
                if rdir.is_dir() and any(
                    rf.is_file() and any(t in rf.read_text(encoding="utf-8", errors="ignore") for t in rule_targets)
                    for rf in rdir.glob("*.md")
                ):
                    other_rule_present = True
                    break

        if not other_rule_present:
            agy_manifest = agy_plugin_dir / "plugin.json"
            desired_manifest = {
                "name": AGY_PLUGIN_NAME,
                "description": "Shared global instructions from ~/.agents/AGENTS.md.",
            }
            manifest_ok = False
            if agy_manifest.is_file():
                try:
                    manifest_ok = _load_json_dict(agy_manifest) == desired_manifest
                except RuntimeError:
                    manifest_ok = False
            if not manifest_ok:
                actions.append(f"write Antigravity plugin manifest {agy_manifest}")
                if apply:
                    if agy_manifest.is_file():
                        _backup_file(agy_manifest, backup_dir, home)
                    _write_json_atomic(agy_manifest, desired_manifest)

            agy_rule = agy_plugin_dir / "rules" / "AGENTS.md"
            desired_rule = f"---\ntrigger: always_on\n---\n\n@[Global instructions]({agents_md})\n"
            current_rule = agy_rule.read_text(encoding="utf-8") if agy_rule.is_file() else None
            if current_rule != desired_rule:
                actions.append(f"write Antigravity global rule {agy_rule}")
                if apply:
                    if agy_rule.is_file():
                        _backup_file(agy_rule, backup_dir, home)
                    _write_text_atomic(agy_rule, desired_rule)

        claude_skills_str = str(home / ".claude" / "skills")
        entries = agy_skills_data.get("entries")
        if not isinstance(entries, list):
            entries = []
            agy_skills_data["entries"] = entries
        has_path = any(isinstance(e, dict) and e.get("path") == claude_skills_str for e in entries)
        if not has_path:
            actions.append(f"add {claude_skills_str} to {agy_skills_json}")
            if apply:
                if agy_skills_json.is_file():
                    _backup_file(agy_skills_json, backup_dir, home)
                entries.append({"path": claude_skills_str})
                _write_json_atomic(agy_skills_json, agy_skills_data)

    # 4. Shared skills in ~/.agents/skills/ + symlinks into ~/.claude/skills/
    skill_names = ["reflect", "meditate"]
    if include_adversarial_review:
        skill_names.append("adversarial-review")
    agents_skills = home / ".agents" / "skills"
    claude_skills = home / ".claude" / "skills"
    shared_skills_dir = claude_skills.exists() and agents_skills.exists() and claude_skills.resolve() == agents_skills.resolve()

    for name in skill_names:
        src_skill = repo_root / "skills" / name
        dst_skill = agents_skills / name
        link_skill = claude_skills / name
        same_content = dst_skill.is_dir() and not dst_skill.is_symlink() and _dirs_identical(src_skill, dst_skill)
        link_ok = shared_skills_dir or (link_skill.exists() and dst_skill.exists() and link_skill.resolve() == dst_skill.resolve())
        if same_content and link_ok:
            continue
        replacing = (dst_skill.exists() and not same_content) or (
            not shared_skills_dir and link_skill.exists() and not link_skill.is_symlink() and not link_ok
        )
        verb = "replace (backup) skill" if replacing else "install skill"
        suffix = "" if shared_skills_dir else f" (symlinked to {link_skill})"
        actions.append(f"{verb} {name} -> {dst_skill}{suffix}")
        if apply:
            agents_skills.mkdir(parents=True, exist_ok=True)
            if not shared_skills_dir:
                claude_skills.mkdir(parents=True, exist_ok=True)
            if not same_content:
                if dst_skill.is_symlink():
                    dst_skill.unlink()
                elif dst_skill.exists():
                    _ensure_backup_dir(backup_dir)
                    b_dst = backup_dir / ".agents" / "skills" / name
                    b_dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(dst_skill, b_dst)
                    shutil.rmtree(dst_skill)
                shutil.copytree(src_skill, dst_skill)
            # Re-check directory equivalence after mkdir
            if claude_skills.exists() and claude_skills.resolve() == agents_skills.resolve():
                continue
            if link_skill.exists() and link_skill.resolve() == dst_skill.resolve():
                continue
            if link_skill.is_symlink():
                link_skill.unlink()
                os.symlink(dst_skill, link_skill)
            elif link_skill.exists():
                _ensure_backup_dir(backup_dir)
                backup_skill = backup_dir / ".claude" / "skills" / name
                backup_skill.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(link_skill, backup_skill)
                shutil.rmtree(link_skill)
                os.symlink(dst_skill, link_skill)
            else:
                os.symlink(dst_skill, link_skill)

    # 5. Session handoff MCP server (~/.agents/mcp/session_handoff.py) + registrations
    if include_session_handoff:
        src_mcp = repo_root / "mcp" / "session_handoff.py"
        mcp_changed = dst_mcp.is_symlink() or not dst_mcp.is_file() or dst_mcp.read_bytes() != src_mcp.read_bytes()
        if mcp_changed:
            verb = "replace (backup)" if (dst_mcp.is_file() and not dst_mcp.is_symlink()) else "install"
            actions.append(f"{verb} session-handoff MCP server -> {dst_mcp}")
            if apply:
                dst_mcp.parent.mkdir(parents=True, exist_ok=True)
                if dst_mcp.is_symlink():
                    dst_mcp.unlink()
                elif dst_mcp.is_file():
                    _backup_file(dst_mcp, backup_dir, home)
                shutil.copy2(src_mcp, dst_mcp)
                os.chmod(dst_mcp, 0o755)

        # 5a. T3 Code settings.json (MCP server + optional unset global defaults)
        if t3_data is not None:
            t3_changed = False
            t3_notes: list[str] = []
            if wire_t3_mcp and (t3_settings.is_file() or apply_t3_defaults):
                t3_servers = t3_data.setdefault("mcpServers", {})
                desired_t3 = {
                    "enabled": True,
                    "transport": {"type": "stdio", "command": py_cmd, "args": py_args, "env": []},
                }
                if t3_servers.get(MCP_NAME) != desired_t3:
                    t3_servers[MCP_NAME] = desired_t3
                    t3_changed = True
                    t3_notes.append(f"register {MCP_NAME} MCP")
            if apply_t3_defaults:
                added_keys: list[str] = []
                for k, v in T3_RECOMMENDED_DEFAULTS.items():
                    if k not in t3_data:
                        t3_data[k] = v
                        added_keys.append(k)
                if added_keys:
                    t3_changed = True
                    t3_notes.append(f"set T3 defaults ({', '.join(added_keys)})")
            if t3_changed:
                actions.append(f"{' and '.join(t3_notes)} in {t3_settings}")
                if apply:
                    existed_t3 = t3_settings.is_file()
                    if existed_t3:
                        _backup_file(t3_settings, backup_dir, home)
                    _write_json_atomic(t3_settings, t3_data)
                    if not existed_t3:
                        os.chmod(t3_settings, 0o600)

        # 5b. Codex config.toml
        if wire_codex and toml_changed:
            actions.append(f"register {MCP_NAME} MCP in {codex_cfg}")
            if apply:
                codex_cfg.parent.mkdir(parents=True, exist_ok=True)
                if codex_cfg.is_file():
                    _backup_file(codex_cfg, backup_dir, home)
                _write_text_atomic(codex_cfg, new_toml)

        # 5c. Antigravity global mcp_config.json
        if wire_antigravity:
            agy_servers = agy_mcp_data.setdefault("mcpServers", {})
            desired_agy = {"command": py_cmd, "args": py_args}
            if agy_servers.get(MCP_NAME) != desired_agy:
                actions.append(f"register {MCP_NAME} MCP in {agy_mcp}")
                if apply:
                    if agy_mcp.is_file():
                        _backup_file(agy_mcp, backup_dir, home)
                    agy_servers[MCP_NAME] = desired_agy
                    _write_json_atomic(agy_mcp, agy_mcp_data)

    # 5d. Apply T3 defaults even if --no-session-handoff was passed
    if not include_session_handoff and apply_t3_defaults and t3_data is not None:
        added_keys = [k for k in T3_RECOMMENDED_DEFAULTS if k not in t3_data]
        if added_keys:
            actions.append(f"set T3 defaults ({', '.join(added_keys)}) in {t3_settings}")
            if apply:
                for k in added_keys:
                    t3_data[k] = T3_RECOMMENDED_DEFAULTS[k]
                existed_t3 = t3_settings.is_file()
                if existed_t3:
                    _backup_file(t3_settings, backup_dir, home)
                _write_json_atomic(t3_settings, t3_data)
                if not existed_t3:
                    os.chmod(t3_settings, 0o600)

    # 6. Shared operational memory ~/.agents/memory/ (never overwrite existing notes)
    mem_dir = home / ".agents" / "memory"
    tmpl_mem = repo_root / "templates" / "memory"
    created_any_mem = False
    for tmpl_file in sorted(tmpl_mem.glob("*.md")):
        dst = mem_dir / tmpl_file.name
        if not dst.exists():
            actions.append(f"create starter memory {dst}")
            created_any_mem = True
            if apply:
                mem_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tmpl_file, dst)

    if shutil.which("git") and not (mem_dir / ".git").exists():
        actions.append(f"git init local history in {mem_dir}")
        if apply:
            mem_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "-C", str(mem_dir), "init", "-b", "main"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if created_any_mem:
                subprocess.run(["git", "-C", str(mem_dir), "add", "."], check=True, stdout=subprocess.DEVNULL)
                name_check = subprocess.run(["git", "-C", str(mem_dir), "config", "user.name"], capture_output=True, text=True)
                email_check = subprocess.run(["git", "-C", str(mem_dir), "config", "user.email"], capture_output=True, text=True)
                if name_check.stdout.strip() and email_check.stdout.strip():
                    subprocess.run(
                        ["git", "-C", str(mem_dir), "-c", "commit.gpgsign=false", "commit", "-m", "Init shared operational memory"],
                        check=True,
                        stdout=subprocess.DEVNULL,
                    )

    # 6b. Shared reference context (~/.agents/context/ or custom pointer in ~/.agents/context.json)
    if include_context:
        if resolved_custom_ctx is not None:
            desired_ctx_cfg = {"path": str(resolved_custom_ctx)}
            if existing_ctx_cfg != desired_ctx_cfg:
                actions.append(f"point shared context at {resolved_custom_ctx} via {ctx_cfg_path}")
                if apply:
                    if ctx_cfg_path.is_file():
                        _backup_file(ctx_cfg_path, backup_dir, home)
                    _write_json_atomic(ctx_cfg_path, desired_ctx_cfg)
        elif not (isinstance(existing_ctx_cfg.get("path"), str) and existing_ctx_cfg["path"].strip()):
            ctx_dir = home / ".agents" / "context"
            tmpl_ctx = repo_root / "templates" / "context"
            created_any_ctx = False
            if tmpl_ctx.is_dir():
                for tmpl_file in sorted(tmpl_ctx.rglob("*.md")):
                    rel = tmpl_file.relative_to(tmpl_ctx)
                    dst = ctx_dir / rel
                    if not dst.exists():
                        actions.append(f"create starter context {dst}")
                        created_any_ctx = True
                        if apply:
                            dst.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(tmpl_file, dst)
            if shutil.which("git") and not (ctx_dir / ".git").exists():
                actions.append(f"git init local history in {ctx_dir}")
                if apply:
                    ctx_dir.mkdir(parents=True, exist_ok=True)
                    subprocess.run(["git", "-C", str(ctx_dir), "init", "-b", "main"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if created_any_ctx:
                        subprocess.run(["git", "-C", str(ctx_dir), "add", "."], check=True, stdout=subprocess.DEVNULL)
                        name_check = subprocess.run(["git", "-C", str(ctx_dir), "config", "user.name"], capture_output=True, text=True)
                        email_check = subprocess.run(["git", "-C", str(ctx_dir), "config", "user.email"], capture_output=True, text=True)
                        if name_check.stdout.strip() and email_check.stdout.strip():
                            subprocess.run(
                                ["git", "-C", str(ctx_dir), "-c", "commit.gpgsign=false", "commit", "-m", "Init shared context"],
                                check=True,
                                stdout=subprocess.DEVNULL,
                            )

    # 7. Optional: disable Claude private auto-memory
    if disable_claude_automemory:
        if claude_settings_data.get("autoMemoryEnabled") is not False:
            actions.append(f"set autoMemoryEnabled=false in {claude_settings_path}")
            if apply:
                if claude_settings_path.is_file():
                    _backup_file(claude_settings_path, backup_dir, home)
                claude_settings_data["autoMemoryEnabled"] = False
                _write_json_atomic(claude_settings_path, claude_settings_data)

    return actions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect or install the shared multi-agent setup.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inspect", action="store_true", help="Inspect current harnesses and memory (read-only)")
    mode.add_argument("--dry-run", action="store_true", help="Print planned changes without writing (default)")
    mode.add_argument("--apply", action="store_true", help="Apply changes safely with backups")
    parser.add_argument("--home", type=Path, default=Path.home(), help="Target home directory (default: ~)")
    codex_grp = parser.add_mutually_exclusive_group()
    codex_grp.add_argument("--codex", dest="wire_codex", action="store_true", default=None, help="Force Codex wiring even if ~/.codex does not exist")
    codex_grp.add_argument("--no-codex", dest="wire_codex", action="store_false", help="Skip Codex wiring")
    agy_grp = parser.add_mutually_exclusive_group()
    agy_grp.add_argument("--antigravity", dest="wire_antigravity", action="store_true", default=None, help="Force Antigravity wiring even if ~/.gemini does not exist")
    agy_grp.add_argument("--no-antigravity", dest="wire_antigravity", action="store_false", help="Skip Antigravity wiring")
    parser.add_argument("--skip-t3-mcp", action="store_true", help="Skip writing ~/.t3/userdata/settings.json (use t3_mcp_server_update when running inside T3)")
    parser.add_argument("--apply-t3-defaults", action="store_true", help="Fill unset recommended global settings in ~/.t3/userdata/settings.json without overwriting existing values")
    parser.add_argument("--no-session-handoff", action="store_true", help="Skip installing the session-handoff MCP server")
    parser.add_argument("--context-dir", type=Path, default=None, help="Point shared context at an existing Markdown folder (writes ~/.agents/context.json)")
    parser.add_argument("--no-context", action="store_true", help="Skip creating the starter ~/.agents/context/ folder")
    parser.add_argument("--include-adversarial-review", action="store_true", help="Also install the adversarial-review skill")
    parser.add_argument("--disable-claude-automemory", action="store_true", help="Set autoMemoryEnabled=false in ~/.claude/settings.json")
    parser.add_argument("--json", action="store_true", help="JSON output (for --inspect)")
    args = parser.parse_args(argv)

    home = args.home.expanduser()
    if args.inspect:
        info = inspect_machine(home)
        if args.json:
            json.dump(info, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            print("# Machine Inspection\n")
            for k, v in info.items():
                print(f"- {k}: {v}")
        return 0

    try:
        actions = run_setup(
            home,
            apply=args.apply,
            wire_codex=args.wire_codex,
            wire_antigravity=args.wire_antigravity,
            wire_t3_mcp=not args.skip_t3_mcp,
            apply_t3_defaults=args.apply_t3_defaults,
            include_session_handoff=not args.no_session_handoff,
            include_context=not args.no_context,
            context_dir=args.context_dir,
            include_adversarial_review=args.include_adversarial_review,
            disable_claude_automemory=args.disable_claude_automemory,
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    prefix = "APPLIED" if args.apply else "DRY RUN"
    if not actions:
        print(f"[{prefix}] Nothing to change: environment is already up to date.")
    else:
        print(f"[{prefix}] {len(actions)} action(s):")
        for act in actions:
            print(f"  - {act}")
    if args.apply and not args.no_session_handoff:
        dst_mcp = home / ".agents" / "mcp" / "session_handoff.py"
        print("\nFor standalone Claude Code CLI, register the MCP server with:")
        print(f"  claude mcp add --scope user {MCP_NAME} -- {_python_bin()} -B {dst_mcp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
