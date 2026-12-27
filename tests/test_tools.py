"""Adapters use real CLI tools on disposable inputs, never importing reviewed code."""

import os
import subprocess
from pathlib import Path

import pytest

from ai_reviewer import tools
from ai_reviewer.models import VerificationStatus
from ai_reviewer.scanner import RepositoryScanner, ScanLimits


@pytest.fixture
def scanner(tmp_path: Path) -> RepositoryScanner:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "app.py").write_text("value = 1\n")
    return RepositoryScanner(tmp_path)


def test_staged_paths_are_filtered(scanner: RepositoryScanner) -> None:
    root = scanner.root
    name = "test odd\nname.py"
    (root / name).write_text("pass\n")
    (root / "secret.py").write_text("pass\n")
    subprocess.run(["git", "add", "--", name, "secret.py"], cwd=root, check=True)
    snapshot = scanner.scan()
    result = tools.staged_python(snapshot)
    assert result.success and result.staged_paths == (name,)
    (root / ".git").rename(root / "old")
    assert not tools.staged_python(snapshot).success


@pytest.mark.parametrize(("tool", "rule"), [("ruff", "F401"), ("bandit", "B101")])
def test_real_diagnostics(scanner: RepositoryScanner, tool: str, rule: str) -> None:
    root = scanner.root
    (root / "ruff.toml").write_text("invalid toml")
    clean = tools.analyze(scanner, "app.py", tool)
    assert clean.success and not clean.findings
    source = "import sensitive_marker\nassert True, 'sensitive_marker'\n"
    (root / "app.py").write_text(source)
    result = tools.analyze(scanner, "app.py", tool)
    assert result.success
    (finding,) = [item for item in result.findings if item.title == f"{tool}: {rule}"]
    assert finding.file_path == "app.py" and rule in finding.evidence
    assert finding.start_line == (1 if tool == "ruff" else 2)
    assert finding.verification_status == VerificationStatus.PENDING
    assert "sensitive_marker" not in result.model_dump_json()
    assert (root / "app.py").read_text() == source


def test_bandit_parse_error_is_not_clean(scanner: RepositoryScanner) -> None:
    (scanner.root / "app.py").write_text("x =\n")
    assert not tools.analyze(scanner, "app.py", "bandit").success


@pytest.mark.parametrize("path", ["../app.py", "ignored.py", "link.py", "config.toml"])
def test_revalidate_inputs(scanner: RepositoryScanner, path: str) -> None:
    root = scanner.root
    (root / ".gitignore").write_text("ignored.py\n")
    (root / "ignored.py").write_text("pass\n")
    (root / "link.py").symlink_to(root / "app.py")
    (root / "config.toml").write_text("")
    assert not tools.analyze(scanner, path, "ruff").success


def test_complete_input_uses_byte_budget(scanner: RepositoryScanner) -> None:
    small = RepositoryScanner(scanner.root, ScanLimits(max_file_bytes=3))
    assert not tools.analyze(small, "app.py", "ruff").success


def test_replaced_file_is_rejected(scanner: RepositoryScanner) -> None:
    path = scanner.root / scanner.scan().source_files[0].path
    path.unlink()
    os.mkfifo(path)
    assert not tools.analyze(scanner, "app.py", "ruff").success


@pytest.mark.parametrize(
    "output", [(2, b"[]"), (1, b"[]"), (0, b"marker"), (1, b"[{}]")]
)
def test_invalid_results(scanner, monkeypatch, output):
    monkeypatch.setattr(tools, "_run", lambda *args: output)
    result = tools.analyze(scanner, "app.py", "ruff")
    assert not result.success and "marker" not in result.error


def test_timeout(scanner, monkeypatch):
    def timeout(*args):
        raise subprocess.TimeoutExpired("marker", 15)

    monkeypatch.setattr(tools, "_run", timeout)
    result = tools.analyze(scanner, "app.py", "bandit")
    assert not result.success and result.error == "Tool timed out"
