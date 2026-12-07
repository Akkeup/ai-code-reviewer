"""Repository scanner behavior and safety boundaries."""

import subprocess
from pathlib import Path

import pytest

from ai_reviewer.scanner import RepositoryScanner, ScanError, ScanLimits


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("ignored.py\nprivate/\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("a = 1\nb = 2\n", encoding="utf-8")
    (tmp_path / "test_app.py").write_text(
        "def test_app():\n    assert True\n", encoding="utf-8"
    )
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (tmp_path / "ignored.py").write_text("secret = 1\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=hidden\n", encoding="utf-8")
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "hidden.py").write_text("secret = 2\n", encoding="utf-8")
    return tmp_path


def test_scan_classifies_files_and_respects_gitignore(repo: Path) -> None:
    snapshot = RepositoryScanner(repo).scan()
    assert [item.path for item in snapshot.source_files] == ["app.py"]
    assert [item.path for item in snapshot.test_files] == ["test_app.py"]
    assert {item.path for item in snapshot.config_files} == {
        ".gitignore",
        "pyproject.toml",
    }
    assert snapshot.total_file_bytes > 0


def test_read_lines_is_bounded_and_rejects_ignored_files(repo: Path) -> None:
    scanner = RepositoryScanner(repo)
    assert scanner.read_lines("app.py", 1, 2) == "a = 1\nb = 2"
    with pytest.raises(ScanError):
        scanner.read_lines("app.py", 1, 3)
    with pytest.raises(ScanError):
        scanner.read_lines("ignored.py", 1, 1)
    with pytest.raises(ScanError):
        scanner.read_lines(".env", 1, 1)


def test_rejects_traversal_and_symlink_escape(repo: Path, tmp_path: Path) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside.py"
    outside.write_text("secret = 1\n", encoding="utf-8")
    (repo / "link.py").symlink_to(outside)
    scanner = RepositoryScanner(repo)
    assert "link.py" not in {item.path for item in scanner.scan().source_files}
    with pytest.raises(ScanError):
        scanner.read_lines("../outside-scanner-test.py", 1, 1)
    with pytest.raises(ScanError):
        scanner.read_lines("link.py", 1, 1)


def test_limits_stop_large_repositories(repo: Path) -> None:
    with pytest.raises(ScanError, match="entry limit"):
        RepositoryScanner(repo, ScanLimits(max_entries=1)).scan()
    with pytest.raises(ScanError, match="byte limit"):
        RepositoryScanner(repo, ScanLimits(max_total_bytes=1)).scan()
    scanner = RepositoryScanner(repo, ScanLimits(max_read_lines=1))
    with pytest.raises(ScanError, match="line range"):
        scanner.read_lines("app.py", 1, 2)


def test_rejects_non_repository(tmp_path: Path) -> None:
    with pytest.raises(ScanError, match="Git worktree"):
        RepositoryScanner(tmp_path)


def test_excludes_binary_and_sensitive_files(repo: Path) -> None:
    (repo / "binary.py").write_bytes(b"first\x00second")
    (repo / "invalid.py").write_bytes(b"\xff\xfe")
    (repo / ".env.local").write_text("PASSWORD=hidden\n", encoding="utf-8")
    (repo / "credentials.py").write_text("token = 'hidden'\n", encoding="utf-8")
    scanner = RepositoryScanner(repo)
    assert [item.path for item in scanner.scan().source_files] == ["app.py"]
    for path in ("binary.py", "invalid.py", ".env.local", "credentials.py"):
        with pytest.raises(ScanError):
            scanner.read_lines(path, 1, 1)
