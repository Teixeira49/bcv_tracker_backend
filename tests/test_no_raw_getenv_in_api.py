"""Guardrail AST (Issue #147): prohíbe lecturas directas de env vars fuera de api/core/config/."""

import ast
from pathlib import Path
from typing import List, Set

API_ROOT = Path(__file__).resolve().parent.parent / "api"
CONFIG_DIR = API_ROOT / "core" / "config"
MAIN_PATH = API_ROOT / "main.py"

# Única excepción permitida: el fallback autocontenido de api/main.py para
# cuando Config mismo falló al importarse.
_ALLOWED_FALLBACK_FUNCS = {"_fallback_is_debug"}


def _collect_env_reads(tree: ast.AST, *, path: Path) -> List[int]:
    """Detecta usos de ``os.getenv`` / ``os.environ`` o imports directos."""
    offending_lines: List[int] = []
    allowed_ranges: Set[int] = set()

    if path == MAIN_PATH:
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.FunctionDef)
                and node.name in _ALLOWED_FALLBACK_FUNCS
                and hasattr(node, "end_lineno")
                and node.end_lineno is not None
            ):
                allowed_ranges.update(range(node.lineno, node.end_lineno + 1))

    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", None)
        if lineno in allowed_ranges:
            continue

        if isinstance(node, ast.ImportFrom) and node.module == "os":
            for alias in node.names:
                if alias.name in {"getenv", "environ"}:
                    offending_lines.append(node.lineno)
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
            and node.attr in {"getenv", "environ"}
        ):
            offending_lines.append(node.lineno)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getenv"
        ):
            offending_lines.append(node.lineno)

    return sorted(set(offending_lines))


def test_no_raw_getenv_or_environ_in_api_outside_config():
    """Ningún módulo de api/ fuera de api/core/config/ lee os.getenv/os.environ."""
    offenders: List[str] = []
    for path in sorted(API_ROOT.rglob("*.py")):
        if CONFIG_DIR in path.parents:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for line in _collect_env_reads(tree, path=path):
            offenders.append(f"{path.relative_to(API_ROOT.parent)}:{line}")

    assert not offenders, (
        "Usa get_settings() de api.core.config en lugar de os.getenv/os.environ. "
        "Ocurrencias encontradas: " + ", ".join(offenders)
    )
