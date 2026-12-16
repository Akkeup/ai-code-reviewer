"""Validated data contracts shared by review components."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ContractModel(BaseModel):
    """Immutable contract that rejects unexpected fields."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class FindingCategory(StrEnum):
    CORRECTNESS = "correctness"
    SECURITY = "security"
    TESTING = "testing"
    PERFORMANCE = "performance"
    MAINTAINABILITY = "maintainability"
    ARCHITECTURE = "architecture"


class VerificationStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"
    UNCONFIRMED = "unconfirmed"


class ReviewMode(StrEnum):
    FULL = "full"
    DIFF = "diff"
    SECURITY = "security"
    TESTS = "tests"


class ExecutionStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


def _relative_file_path(value: str) -> str:
    if not value or "\\" in value or "\x00" in value:
        raise ValueError("File path must be a nonempty POSIX relative path")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError("File path must stay inside the repository")
    return value


class RepositoryInfo(ContractModel):
    """Metadata about the repository and its bounded inventory."""

    root: Path
    source_files: int = Field(ge=0)
    test_files: int = Field(ge=0)
    config_files: int = Field(ge=0)
    total_file_bytes: int = Field(ge=0)

    @field_validator("root")
    @classmethod
    def absolute_root(cls, value: Path) -> Path:
        if not value.is_absolute():
            raise ValueError("Repository root must be absolute")
        return value


class SourceFile(ContractModel):
    """A selected source file, optionally carrying bounded content."""

    path: str
    size_bytes: int = Field(ge=0)
    content: str | None = None

    @field_validator("path")
    @classmethod
    def valid_path(cls, value: str) -> str:
        return _relative_file_path(value)


class CodeLocation(ContractModel):
    """An inclusive range in a repository-relative file."""

    file_path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)

    @field_validator("file_path")
    @classmethod
    def valid_path(cls, value: str) -> str:
        return _relative_file_path(value)

    @model_validator(mode="after")
    def ordered_lines(self) -> Self:
        if self.end_line < self.start_line:
            raise ValueError("end_line must not precede start_line")
        return self


class Finding(CodeLocation):
    """A candidate issue with evidence and independent verification state."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    category: FindingCategory
    severity: Severity
    evidence: str = Field(min_length=1)
    recommendation: str = Field(min_length=1)
    source: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    verification_status: VerificationStatus = VerificationStatus.PENDING


class ToolResult(ContractModel):
    """Outcome of a deterministic tool invocation."""

    tool: str = Field(min_length=1)
    success: bool
    findings: tuple[Finding, ...] = ()
    error: str | None = None
    duration_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def coherent_outcome(self) -> Self:
        if self.success and self.error is not None:
            raise ValueError("Successful tool result cannot contain an error")
        if not self.success and not self.error:
            raise ValueError("Failed tool result requires an error")
        return self


class TestExecutionResult(ContractModel):
    """Measured test execution, without raw logs that could contain secrets."""

    executed: bool
    success: bool | None = None
    exit_code: int | None = None
    summary: str | None = None

    @model_validator(mode="after")
    def coherent_execution(self) -> Self:
        if self.executed and (self.success is None or self.exit_code is None):
            raise ValueError("Executed tests require success and exit_code")
        if not self.executed and (
            self.success is not None or self.exit_code is not None
        ):
            raise ValueError("Skipped tests cannot have measured results")
        return self


class ReviewConfig(ContractModel):
    """Bounded review settings; cloud access requires an explicit flag."""

    repository_path: Path
    mode: ReviewMode = ReviewMode.FULL
    provider: str = "none"
    model: str | None = None
    allow_cloud: bool = False
    run_tests: bool = False
    max_iterations: int = Field(default=2, ge=0, le=5)
    max_llm_calls: int = Field(default=20, ge=0)
    timeout_seconds: int = Field(default=300, gt=0)
    max_context_chars: int = Field(default=100_000, gt=0)

    @model_validator(mode="after")
    def provider_policy(self) -> Self:
        if self.provider not in ("none", "openai", "ollama", "fake"):
            raise ValueError("Unsupported LLM provider")
        if self.provider == "openai" and not self.allow_cloud:
            raise ValueError("OpenAI requires explicit allow_cloud consent")
        if self.provider != "none" and not self.model:
            raise ValueError("An LLM provider requires a model name")
        if self.provider == "none" and self.model is not None:
            raise ValueError("No-LLM mode cannot specify a model")
        return self


class ReviewReport(ContractModel):
    """Structured review outcome; public export still requires redaction."""

    repository: RepositoryInfo
    mode: ReviewMode
    status: ExecutionStatus
    checked_files: tuple[str, ...] = ()
    findings: tuple[Finding, ...] = ()
    tool_results: tuple[ToolResult, ...] = ()
    models_used: tuple[str, ...] = ()
    test_result: TestExecutionResult | None = None
    errors: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    duration_ms: int = Field(ge=0)
    token_usage: int | None = Field(default=None, ge=0)

    @field_validator("checked_files")
    @classmethod
    def valid_checked_files(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_relative_file_path(path) for path in value)

    @model_validator(mode="after")
    def no_false_success(self) -> Self:
        if self.status == ExecutionStatus.COMPLETED and self.errors:
            raise ValueError("A completed report cannot contain execution errors")
        if self.status == ExecutionStatus.COMPLETED and any(
            not result.success for result in self.tool_results
        ):
            raise ValueError("A completed report cannot contain failed tools")
        if (
            self.status == ExecutionStatus.COMPLETED
            and self.test_result is not None
            and self.test_result.executed
            and not self.test_result.success
        ):
            raise ValueError("A completed report cannot contain failed tests")
        return self
