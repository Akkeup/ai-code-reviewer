"""Read-only, bounded inventory and source access for local Git repositories."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path


class ScanError(Exception):
    """The repository cannot be scanned safely or within configured limits."""


@dataclass(frozen=True)
class ScanLimits:
    max_entries: int = 10_000
    max_files: int = 2_000
    max_file_bytes: int = 256_000
    max_total_bytes: int = 10_000_000
    max_read_lines: int = 200

    def __post_init__(self) -> None:
        if min(vars(self).values()) <= 0:
            raise ValueError("All scan limits must be positive")


@dataclass(frozen=True)
class FileInfo:
    path: str
    size_bytes: int


@dataclass(frozen=True)
class RepositorySnapshot:
    root: Path
    source_files: tuple[FileInfo, ...]
    test_files: tuple[FileInfo, ...]
    config_files: tuple[FileInfo, ...]
    entries_seen: int
    total_file_bytes: int


_EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".tox",
    ".nox",
    "node_modules",
    "build",
    "dist",
    ".idea",
    ".vscode",
    "site-packages",
}
_EXCLUDED_NAMES = {".env", ".netrc", ".pypirc", "id_rsa", "id_ed25519"}
_SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".sqlite", ".db"}
_CONFIG_NAMES = {
    "pyproject.toml",
    "setup.cfg",
    "tox.ini",
    "pytest.ini",
    "Dockerfile",
    ".gitignore",
}
_CONFIG_SUFFIXES = {".toml", ".yaml", ".yml", ".ini", ".cfg"}


def _sensitive_name(path: Path) -> bool:
    name = path.name.lower()
    return (
        name in _EXCLUDED_NAMES
        or name.startswith(".env.")
        or any(word in name for word in ("secret", "credential", "private_key"))
        or path.suffix.lower() in _SECRET_SUFFIXES
    )


def _excluded_dir(name: str) -> bool:
    return name in _EXCLUDED_DIRS or name.startswith(".venv")


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("git")
    if executable is None:
        raise ScanError("Git is unavailable")
    try:
        return subprocess.run(
            [executable, *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScanError("Git is unavailable or timed out") from exc


class RepositoryScanner:
    """Inventory a Git worktree and read eligible files without modifying it."""

    def __init__(self, path: str | Path, limits: ScanLimits | None = None) -> None:
        self.root = Path(path).expanduser().resolve()
        self.limits = limits or ScanLimits()
        if not self.root.is_dir():
            raise ScanError("Repository path is not a directory")
        result = _git(self.root, "rev-parse", "--show-toplevel")
        if result.returncode != 0 or Path(result.stdout.strip()).resolve() != self.root:
            raise ScanError("Path must be the root of a Git worktree")

    def _ignored(self, relative: Path) -> bool:
        result = _git(
            self.root, "check-ignore", "--no-index", "--quiet", "--", str(relative)
        )
        if result.returncode not in (0, 1):
            raise ScanError("Git ignore check failed")
        return result.returncode == 0

    def _eligible_path(self, relative: Path) -> Path:
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise ScanError("File path must stay inside the repository")
        if any(_excluded_dir(part) for part in relative.parts[:-1]):
            raise ScanError("File is in an excluded directory")
        if _sensitive_name(relative):
            raise ScanError("Sensitive or unsupported file")
        candidate = self.root / relative
        if any(
            part.is_symlink()
            for part in [candidate, *candidate.parents]
            if part != self.root
        ):
            raise ScanError("Symlink paths are not allowed")
        if not candidate.resolve().is_relative_to(self.root):
            raise ScanError("File path escapes the repository")
        if self._ignored(relative):
            raise ScanError("File is ignored by Git")
        return candidate

    def scan(self) -> RepositorySnapshot:
        """Return a bounded inventory of Python and project configuration files."""
        source: list[FileInfo] = []
        tests: list[FileInfo] = []
        configs: list[FileInfo] = []
        entries = 0
        total_bytes = 0
        pending = [self.root]
        while pending:
            directory = pending.pop()
            try:
                with os.scandir(directory) as children:
                    for entry in children:
                        entries += 1
                        if entries > self.limits.max_entries:
                            raise ScanError("Repository entry limit exceeded")
                        relative = Path(entry.path).relative_to(self.root)
                        if entry.is_symlink() or _sensitive_name(relative):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if not _excluded_dir(entry.name) and not self._ignored(
                                relative
                            ):
                                pending.append(Path(entry.path))
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        kind = self._kind(relative)
                        if kind is None or self._ignored(relative):
                            continue
                        size = entry.stat(follow_symlinks=False).st_size
                        if size > self.limits.max_file_bytes:
                            continue
                        data = self._read_bytes(Path(entry.path))
                        if len(data) > self.limits.max_file_bytes or b"\x00" in data:
                            continue
                        try:
                            data.decode("utf-8")
                        except UnicodeDecodeError:
                            continue
                        size = len(data)
                        total_bytes += size
                        if total_bytes > self.limits.max_total_bytes:
                            raise ScanError("Repository byte limit exceeded")
                        if (
                            len(source) + len(tests) + len(configs)
                            >= self.limits.max_files
                        ):
                            raise ScanError("Repository file limit exceeded")
                        info = FileInfo(relative.as_posix(), size)
                        {"source": source, "test": tests, "config": configs}[
                            kind
                        ].append(info)
            except OSError as exc:
                raise ScanError("Cannot list repository directory") from exc
        return RepositorySnapshot(
            self.root,
            tuple(sorted(source, key=lambda item: item.path)),
            tuple(sorted(tests, key=lambda item: item.path)),
            tuple(sorted(configs, key=lambda item: item.path)),
            entries,
            total_bytes,
        )

    @staticmethod
    def _kind(path: Path) -> str | None:
        if path.suffix == ".py":
            if (
                path.name.startswith("test_")
                or path.name.endswith("_test.py")
                or "tests" in path.parts
            ):
                return "test"
            return "source"
        if (
            path.name in _CONFIG_NAMES
            or path.name.startswith("requirements")
            and path.suffix == ".txt"
        ):
            return "config"
        if path.suffix in _CONFIG_SUFFIXES:
            return "config"
        return None

    def _read_bytes(self, candidate: Path) -> bytes:
        try:
            descriptor = os.open(candidate, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as stream:
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    raise ScanError("Expected a regular file")
                return stream.read(self.limits.max_file_bytes + 1)
        except OSError as exc:
            raise ScanError("Cannot read source file") from exc

    def _read_text(self, path: str | Path) -> str:
        relative = Path(path)
        candidate = self._eligible_path(relative)
        if self._kind(relative) is None:
            raise ScanError("Unsupported file type")
        data = self._read_bytes(candidate)
        if len(data) > self.limits.max_file_bytes or b"\x00" in data:
            raise ScanError("File is too large or binary")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ScanError("File is not UTF-8") from exc

    def read_python(self, path: str) -> str:
        """Read a complete size-bounded Python input for local static analysis."""
        if Path(path).suffix != ".py":
            raise ScanError("Expected Python source")
        return self._read_text(path)

    def read_lines(self, path: str | Path, start: int, end: int) -> str:
        """Read an inclusive line range from an eligible, bounded UTF-8 file."""
        if start < 1 or end < start or end - start + 1 > self.limits.max_read_lines:
            raise ScanError("Invalid or oversized line range")
        lines = self._read_text(path).splitlines()
        if end > len(lines):
            raise ScanError("Line range exceeds file length")
        return "\n".join(lines[start - 1 : end])
