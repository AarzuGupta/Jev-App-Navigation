"""Agents must never see the expected answer: no grader imports, no reads of config/routes/."""

import ast
from pathlib import Path

AGENT_DIRS = [Path(__file__).parents[1] / "src" / "mapsagent" / d for d in ("agents", "observe", "models")]


def test_agents_do_not_import_grader_or_read_routes():
    for d in AGENT_DIRS:
        for f in d.glob("*.py"):
            src = f.read_text()
            assert "config/routes" not in src and "routes/" not in src, f
            for node in ast.walk(ast.parse(src)):
                if isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert "grader" not in mod and "harness" not in mod, f"{f}: imports {mod}"
                if isinstance(node, ast.Import):
                    assert not any("grader" in a.name for a in node.names), f
