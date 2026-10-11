#!/usr/bin/env python3
"""Dependency-free package consistency checks for Build Steward."""

from __future__ import annotations

import json
import os
import re
import struct
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/build-steward"
EXPECTED_NAME = "build-steward"
EXPECTED_VERSION = "0.2.0"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def require(condition: bool, message: str, failures: list[str]) -> None:
    if not condition:
        failures.append(message)


def main() -> int:
    failures: list[str] = []
    expected_files = [
        ROOT / ".agents/plugins/marketplace.json",
        ROOT / ".claude-plugin/marketplace.json",
        PLUGIN / ".codex-plugin/plugin.json",
        PLUGIN / "plugin.json",
        PLUGIN / ".claude-plugin/plugin.json",
        PLUGIN / "skills/build-space/SKILL.md",
        PLUGIN / "skills/build-space/agents/openai.yaml",
        PLUGIN / "skills/build-space/references/safety-contract.md",
        PLUGIN / "skills/build-space/scripts/build_steward.py",
        ROOT / "tests/evals.json",
        ROOT / "LICENSE",
    ]
    for path in expected_files:
        require(path.is_file(), f"missing required file: {path.relative_to(ROOT)}", failures)

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1

    codex = load_json(PLUGIN / ".codex-plugin/plugin.json")
    portable = load_json(PLUGIN / "plugin.json")
    claude = load_json(PLUGIN / ".claude-plugin/plugin.json")
    openai_market = load_json(ROOT / ".agents/plugins/marketplace.json")
    claude_market = load_json(ROOT / ".claude-plugin/marketplace.json")
    evals = load_json(ROOT / "tests/evals.json")

    for label, manifest in (("Codex", codex), ("Claude", claude)):
        require(manifest.get("name") == EXPECTED_NAME, f"{label} manifest name mismatch", failures)
        require(manifest.get("version") == EXPECTED_VERSION, f"{label} manifest version mismatch", failures)
        require(bool(manifest.get("description")), f"{label} manifest description missing", failures)
        require(manifest.get("author", {}).get("name") == "FibonacciAi", f"{label} author mismatch", failures)
        require(
            manifest.get("author", {}).get("url") == "https://github.com/FibonacciAi",
            f"{label} author URL mismatch",
            failures,
        )

    require(PLUGIN.name == EXPECTED_NAME, "plugin folder does not match manifest name", failures)
    require(openai_market.get("name") == EXPECTED_NAME, "OpenAI marketplace name mismatch", failures)
    require(claude_market.get("name") == EXPECTED_NAME, "Claude marketplace name mismatch", failures)
    require(openai_market["plugins"][0]["source"]["path"] == "./plugins/build-steward", "OpenAI source path mismatch", failures)
    require(claude_market["plugins"][0]["source"] == "./plugins/build-steward", "Claude source path mismatch", failures)
    require(claude_market["plugins"][0].get("version") == EXPECTED_VERSION, "Claude marketplace version mismatch", failures)

    prompts = codex.get("interface", {}).get("defaultPrompt", [])
    require(isinstance(prompts, list) and 1 <= len(prompts) <= 3, "OpenAI starter prompts must contain 1-3 entries", failures)
    if isinstance(prompts, list):
        require(all(isinstance(value, str) and len(value) <= 128 for value in prompts), "OpenAI starter prompt exceeds 128 characters", failures)

    interface = codex.get("interface", {})
    require(portable.get("name") == EXPECTED_NAME and portable.get("version") == EXPECTED_VERSION, "portable identity/version mismatch", failures)
    require(portable.get("extensions", {}).get("com.openai", {}).get("interface") == interface, "portable listing differs from compatibility overlay", failures)
    require(not any(key in portable for key in ("interface", "skills", "apps", "mcpServers")), "portable manifest contains legacy top-level declarations", failures)
    require(len(interface.get("shortDescription", "")) <= 30, "subtitle exceeds 30 characters", failures)
    require(bool(portable.get("extensions", {}).get("com.openai", {}).get("publication", {}).get("release_notes")), "release notes missing", failures)
    require(interface.get("shortDescription") == "Audit local build residue", "OpenAI subtitle mismatch", failures)
    for field, expected in (
        ("websiteURL", "https://github.com/FibonacciAi/build-steward"),
        ("privacyPolicyURL", "https://github.com/FibonacciAi/build-steward/blob/main/docs/privacy.md"),
        ("termsOfServiceURL", "https://github.com/FibonacciAi/build-steward/blob/main/docs/terms.md"),
        ("supportURL", "https://github.com/FibonacciAi/build-steward/blob/main/docs/support.md"),
    ):
        require(interface.get(field) == expected, f"OpenAI {field} mismatch", failures)
    icon_path = PLUGIN / "assets/build-steward-icon.png"
    require(icon_path.is_file(), "package icon missing", failures)
    if icon_path.is_file():
        header = icon_path.read_bytes()[:24]
        require(header[:8] == b"\x89PNG\r\n\x1a\n", "package icon is not a PNG", failures)
        if len(header) == 24:
            width, height = struct.unpack(">II", header[16:24])
            require(width == height and width >= 256, "package icon must be square and at least 256px", failures)

    require(len(evals.get("positive", [])) >= 5, "need at least five positive eval cases", failures)
    require(len(evals.get("negative", [])) >= 3, "need at least three negative eval cases", failures)
    require(evals.get("data_class") == "synthetic-only", "evals must be labeled synthetic-only", failures)

    skill_text = (PLUGIN / "skills/build-space/SKILL.md").read_text(encoding="utf-8")
    require(skill_text.startswith("---\n"), "SKILL.md frontmatter missing", failures)
    require(re.search(r"^name: build-space$", skill_text, re.MULTILINE) is not None, "SKILL.md name mismatch", failures)
    require(re.search(r"^description: .+", skill_text, re.MULTILINE) is not None, "SKILL.md description missing", failures)

    engine_path = PLUGIN / "skills/build-space/scripts/build_steward.py"
    try:
        compile(engine_path.read_text(encoding="utf-8"), str(engine_path), "exec")
    except SyntaxError as error:
        failures.append(f"engine syntax error: {error}")

    private_home = str(Path.home())
    private_project_markers = (
        "_".join(("whitespace", "master")),
        "_".join(("pending", "sync")),
    )
    forbidden = (private_home, *private_project_markers)
    unfinished_marker = "[" + "TODO:"
    for path in ROOT.rglob("*"):
        if ".git" in path.relative_to(ROOT).parts:
            continue
        if not path.is_file() or path.suffix in {".pyc", ".png"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for marker in forbidden:
            require(marker not in text, f"private/local marker found in {path.relative_to(ROOT)}", failures)
        require(unfinished_marker not in text, f"unfinished scaffold placeholder in {path.relative_to(ROOT)}", failures)

    symlinks = [str(path.relative_to(ROOT)) for path in ROOT.rglob("*") if ".git" not in path.relative_to(ROOT).parts and path.is_symlink()]
    require(not symlinks, f"package contains symlinks: {symlinks}", failures)

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print("Build Steward package checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
