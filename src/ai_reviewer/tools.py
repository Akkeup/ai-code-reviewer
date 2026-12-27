"""Local, read-only adapters for staged paths and single-file diagnostics."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Literal

from .models import Finding, FindingCategory, Severity, ToolResult
from .scanner import RepositoryScanner, RepositorySnapshot, ScanError

Analyzer = Literal["ruff", "bandit"]
_COMMANDS = {
    "ruff": ("ruff", "check", "--isolated", "--no-cache", "--output-format=json", "-"),
    "bandit": ("bandit", "-q", "-f", "json", "-"),
}


class GitResult(ToolResult):
    """Only paths present in both the index diff and the Python inventory."""

    staged_paths: tuple[str, ...] = ()


def _elapsed(start: float) -> int:
    return int((monotonic() - start) * 1000)


def _run(args: list[str], cwd: Path, data: bytes = b"") -> tuple[int, bytes]:
    result = subprocess.run(
        args,
        cwd=cwd,
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={
            "PATH": os.defpath,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_NO_LAZY_FETCH": "1",
        },
        timeout=15,
        check=False,
    )
    if len(result.stdout) > 4_000_000:
        raise ValueError("Output exceeds parsing budget")
    return result.returncode, result.stdout


def staged_python(snapshot: RepositorySnapshot) -> GitResult:
    """List staged Python paths; never load a patch or invoke external diff tools."""
    start = monotonic()
    try:
        code, raw = _run(
            [
                "git",
                "-c",
                "core.fsmonitor=false",
                "diff",
                "--cached",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "--name-only",
                "--diff-filter=AM",
                "-z",
                "--",
            ],
            snapshot.root,
        )
        if code or (raw and not raw.endswith(b"\0")):
            raise ValueError
        changed = set(raw.split(b"\0"))
        paths = sorted(
            f.path
            for f in (*snapshot.source_files, *snapshot.test_files)
            if os.fsencode(f.path) in changed
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return GitResult(
            tool="git",
            success=False,
            error="Cannot list staged paths",
            duration_ms=_elapsed(start),
        )
    return GitResult(
        tool="git", success=True, staged_paths=tuple(paths), duration_ms=_elapsed(start)
    )


def _finding(tool: Analyzer, path: str, index: int, item: dict) -> Finding:
    if tool == "ruff":
        rule = item["code"]
        line = item["location"]["row"]
        if not re.fullmatch(r"[A-Z]{1,5}\d{1,4}|invalid-syntax", rule):
            raise ValueError
        severity = Severity.LOW
        category = FindingCategory.MAINTAINABILITY
        if rule == "invalid-syntax" or rule.startswith("F"):
            category = FindingCategory.CORRECTNESS
        confidence = 1.0
    else:
        rule = item["test_id"]
        if not re.fullmatch(r"B\d{3}", rule):
            raise ValueError
        line = item["line_number"]
        severity = Severity(item["issue_severity"].lower())
        category = FindingCategory.SECURITY
        confidence = {"LOW": 0.3, "MEDIUM": 0.6, "HIGH": 0.9}[item["issue_confidence"]]
    # Messages, fixes and source excerpts may contain sensitive literals.
    return Finding(
        id=f"{tool}:{path}:{rule}:{line}:{index}",
        file_path=path,
        start_line=line,
        end_line=line,
        source=tool,
        title=f"{tool}: {rule}",
        category=category,
        severity=severity,
        confidence=confidence,
        description=f"{tool} reported rule {rule}.",
        evidence=f"{rule} at line {line}",
        recommendation=f"Review the reported line against {tool} rule {rule}.",
    )


def analyze(scanner: RepositoryScanner, path: str, tool: Analyzer) -> ToolResult:
    """Analyze the current worktree file, even when only part of it is staged."""
    if tool not in _COMMANDS:
        raise ValueError("Unsupported analyzer")
    start = monotonic()
    try:
        data = scanner.read_python(path).encode("utf-8")
        with TemporaryDirectory() as directory:
            code, raw = _run(
                [sys.executable, "-I", "-m", *_COMMANDS[tool]], Path(directory), data
            )
        if code not in (0, 1):
            raise ValueError
        items = json.loads(raw)
        if tool == "bandit":
            if items["errors"] != []:
                raise ValueError
            items = items["results"]
        if not isinstance(items, list) or bool(items) != bool(code):
            raise ValueError
        findings = tuple(_finding(tool, path, i, row) for i, row in enumerate(items))
    except subprocess.TimeoutExpired:
        error = "Tool timed out"
    except (OSError, ScanError):
        error = "Cannot read input or run tool"
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        error = "Tool failed or returned invalid output"
    else:
        return ToolResult(
            tool=tool, success=True, findings=findings, duration_ms=_elapsed(start)
        )
    return ToolResult(
        tool=tool, success=False, error=error, duration_ms=_elapsed(start)
    )
