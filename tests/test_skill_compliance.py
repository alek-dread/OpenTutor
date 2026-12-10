"""Validate strict compliance with Agent Skills open standard and Antigravity CLI limits."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "opentutor"
SKILL_MD = SKILL_DIR / "SKILL.md"
ENGINE = SKILL_DIR / "scripts" / "opentutor.py"


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", text, re.DOTALL)
    if not m:
        raise AssertionError("SKILL.md missing valid YAML frontmatter delimited by ---")
    raw_fm, body = m.group(1), m.group(2)
    fields: dict[str, str] = {}
    current_key: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if current_key is not None:
            fields[current_key] = " ".join(s.strip() for s in buf if s.strip()).strip().strip('"').strip("'")

    for line in raw_fm.splitlines():
        if re.match(r"^[a-zA-Z0-9_-]+:\s*", line):
            flush()
            k, v = line.split(":", 1)
            current_key = k.strip()
            v = v.strip()
            buf = [] if v in (">-", ">", "|-", "|", "") else [v]
        elif current_key is not None and (line.startswith(" ") or line.startswith("\t")):
            buf.append(line)
    flush()
    return fields, body


class TestSkillCompliance(unittest.TestCase):
    def test_required_structure_exists(self) -> None:
        self.assertTrue(SKILL_MD.is_file(), "SKILL.md must exist")
        self.assertTrue(ENGINE.is_file(), "scripts/opentutor.py must exist")
        refs_dir = SKILL_DIR / "references"
        self.assertTrue(refs_dir.is_dir(), "references/ directory must exist")
        # One-level-deep references constraint
        for item in refs_dir.rglob("*"):
            self.assertEqual(
                item.parent, refs_dir, f"Reference file {item} must be one level deep inside references/"
            )

    def test_frontmatter_agentskills_spec(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        fm, body = parse_frontmatter(text)
        name = fm.get("name", "")
        desc = fm.get("description", "")

        self.assertEqual(name, SKILL_DIR.name, "frontmatter `name` must match skill directory name")
        self.assertLessEqual(len(name), 64)
        self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")

        self.assertTrue(desc, "frontmatter `description` must be non-empty")
        self.assertLessEqual(len(desc), 1024, f"description too long: {len(desc)} > 1024")
        self.assertIn("Don't use", desc, "description should include negative triggers per Antigravity guidelines")

        # Body size & line budgets (Agent Skills < 500 lines; Antigravity preload ceiling 24,000 bytes)
        line_count = len(text.splitlines())
        body_bytes = len(body.encode("utf-8"))
        self.assertLess(line_count, 500, f"SKILL.md has {line_count} lines (recommended < 500)")
        self.assertLess(body_bytes, 24000, f"SKILL.md body is {body_bytes} bytes (limit 24,000)")

    def test_all_markdown_links_resolve_and_no_orphaned_refs(self) -> None:
        refs = sorted((SKILL_DIR / "references").glob("*.md"))
        md_files = [SKILL_MD, *refs]
        link_re = re.compile(r"\[[^\]]+\]\(([^)#]+)\)")
        referenced_from_skill: set[Path] = set()
        for md in md_files:
            content = md.read_text(encoding="utf-8")
            # Ensure every reference file fits easily in a single read (800 lines / 45 KiB)
            self.assertLess(len(content.splitlines()), 800, f"{md.name} exceeds 800-line ceiling")
            self.assertLess(len(content.encode("utf-8")), 46080, f"{md.name} exceeds 45 KiB ceiling")
            # Ensure no invalid Antigravity CLI tool name crept in
            self.assertNotIn(
                "ask_user_question",
                content,
                f"{md.name} references non-existent tool `ask_user_question` instead of `ask_question`",
            )
            for target in link_re.findall(content):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                resolved = (md.parent / target).resolve()
                self.assertTrue(resolved.exists(), f"Broken link `{target}` in {md}")
                if md == SKILL_MD:
                    referenced_from_skill.add(resolved)
        for rf in refs:
            self.assertIn(rf.resolve(), referenced_from_skill, f"Orphaned reference file not linked in SKILL.md: {rf.name}")

    def test_zero_external_dependencies_in_engine(self) -> None:
        tree = ast.parse(ENGINE.read_text(encoding="utf-8"))
        stdlib = sys.stdlib_module_names
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        external = imported - stdlib
        self.assertEqual(external, set(), f"Non-stdlib imports detected: {external}")

    def test_cli_help_all_groups_and_subcommands(self) -> None:
        commands = [
            [],
            ["init"],
            ["doctor"],
            ["session"],
            ["session", "teach"],
            ["session", "resume"],
            ["session", "extract-context"],
            ["practice"],
            ["practice", "status"],
            ["graph"],
            ["graph", "inspect"],
            ["graph", "digest"],
            ["review"],
            ["review", "list"],
            ["review", "remove-cue"],
        ]
        for cmd in commands:
            proc = subprocess.run(
                [sys.executable, "-B", str(ENGINE), *cmd, "--help"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"--help failed for {cmd}: {proc.stderr}")
            self.assertIn("usage:", proc.stdout.lower())


if __name__ == "__main__":
    unittest.main()
