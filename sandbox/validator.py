"""Static validation of generated research code before execution.

Rejects dangerous imports, forbidden calls, dunder-attribute escapes and files
over budget. This is a defense-in-depth layer, not the security boundary.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

FORBIDDEN_MODULES = {
    "ctypes",
    "multiprocessing",
    "os",
    "pickle",
    "pty",
    "requests",
    "shutil",
    "signal",
    "socket",
    "subprocess",
    "sys",
    "tempfile",
    "urllib",
    "http",
    "ftplib",
    "telnetlib",
    "webbrowser",
    "resource",
    "importlib",
    "builtins",
}

FORBIDDEN_CALLS = {
    "eval",
    "exec",
    "compile",
    "__import__",
    "input",
    "breakpoint",
    "globals",
    "locals",
    "vars",
    "getattr",
    "setattr",
    "delattr",
}

FORBIDDEN_ATTR_PREFIXES = ("__",)
MAX_SOURCE_BYTES = 200_000


@dataclass
class ValidationIssue:
    code: str
    message: str
    line: int | None = None


@dataclass
class ValidationReport:
    ok: bool
    issues: list[ValidationIssue] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "imports": self.imports,
            "issues": [
                {"code": i.code, "message": i.message, "line": i.line} for i in self.issues
            ],
        }


def validate_source(source: str, allowed_imports: list[str] | set[str]) -> ValidationReport:
    issues: list[ValidationIssue] = []
    imports: list[str] = []

    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        return ValidationReport(
            ok=False,
            issues=[ValidationIssue("too_large", f"source exceeds {MAX_SOURCE_BYTES} bytes")],
        )
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return ValidationReport(
            ok=False,
            issues=[ValidationIssue("syntax_error", str(exc), exc.lineno)],
        )

    allowed = set(allowed_imports)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
            )
            for name in names:
                top = name.split(".")[0]
                imports.append(top)
                if top in FORBIDDEN_MODULES:
                    issues.append(
                        ValidationIssue(
                            "forbidden_import",
                            f"import of '{top}' is not allowed in the sandbox",
                            getattr(node, "lineno", None),
                        )
                    )
                elif top not in allowed:
                    issues.append(
                        ValidationIssue(
                            "import_not_allowlisted",
                            f"import of '{top}' is not in the dependency allowlist",
                            getattr(node, "lineno", None),
                        )
                    )
        elif isinstance(node, ast.Call):
            func = node.func
            name = ""
            if isinstance(func, ast.Name):
                name = func.id
            elif isinstance(func, ast.Attribute):
                name = func.attr
            if name in FORBIDDEN_CALLS:
                issues.append(
                    ValidationIssue(
                        "forbidden_call",
                        f"call to '{name}' is not allowed",
                        getattr(node, "lineno", None),
                    )
                )
        elif isinstance(node, ast.Attribute) and node.attr.startswith(FORBIDDEN_ATTR_PREFIXES):
            issues.append(
                    ValidationIssue(
                        "dunder_access",
                        f"access to dunder attribute '{node.attr}' is not allowed",
                        getattr(node, "lineno", None),
                    )
                )

    return ValidationReport(ok=not issues, issues=issues, imports=sorted(set(imports)))
