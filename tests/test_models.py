"""Validation tests for review data contracts."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from ai_reviewer.models import (
    CodeLocation,
    ExecutionStatus,
    Finding,
    FindingCategory,
    RepositoryInfo,
    ReviewConfig,
    ReviewMode,
    ReviewReport,
    Severity,
    SourceFile,
    ToolResult,
    VerificationStatus,
)
from ai_reviewer.models import (
    TestExecutionResult as ExecutionResult,
)


def finding_data() -> dict[str, object]:
    return {
        "id": "f-1",
        "title": "Missing validation",
        "description": "The input is used without a check.",
        "category": FindingCategory.CORRECTNESS,
        "severity": Severity.MEDIUM,
        "file_path": "src/app.py",
        "start_line": 3,
        "end_line": 4,
        "evidence": "value = input_data",
        "recommendation": "Validate input_data.",
        "source": "code-reviewer",
        "confidence": 0.8,
    }


def test_finding_keeps_severity_confidence_and_verification_separate() -> None:
    finding = Finding(**finding_data())
    assert finding.severity == Severity.MEDIUM
    assert finding.confidence == 0.8
    assert finding.verification_status == VerificationStatus.PENDING
    assert Finding.model_validate_json(finding.model_dump_json()) == finding


@pytest.mark.parametrize("path", ["../escape.py", "/tmp/file.py", "a\\b.py", "a//b.py"])
def test_rejects_unsafe_file_paths(path: str) -> None:
    with pytest.raises(ValidationError):
        SourceFile(path=path, size_bytes=1)


def test_rejects_bad_line_range_and_confidence() -> None:
    with pytest.raises(ValidationError):
        CodeLocation(file_path="app.py", start_line=4, end_line=3)
    data = finding_data()
    data["confidence"] = 1.1
    with pytest.raises(ValidationError):
        Finding(**data)


def test_rejects_unknown_fields_and_mutation() -> None:
    with pytest.raises(ValidationError):
        SourceFile(path="app.py", size_bytes=1, unexpected="value")
    source = SourceFile(path="app.py", size_bytes=1)
    with pytest.raises(ValidationError):
        source.size_bytes = 2


def test_cloud_provider_requires_explicit_consent(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="allow_cloud"):
        ReviewConfig(repository_path=tmp_path, provider="openai", model="test-model")
    config = ReviewConfig(
        repository_path=tmp_path,
        provider="openai",
        model="test-model",
        allow_cloud=True,
    )
    assert config.allow_cloud
    with pytest.raises(ValidationError):
        ReviewConfig(repository_path=tmp_path, max_iterations=6)


def test_tool_and_test_results_require_coherent_states() -> None:
    with pytest.raises(ValidationError):
        ToolResult(tool="ruff", success=False, duration_ms=1)
    with pytest.raises(ValidationError):
        ToolResult(tool="ruff", success=True, error="failed", duration_ms=1)
    with pytest.raises(ValidationError):
        ExecutionResult(executed=False, success=True, exit_code=0)
    assert ExecutionResult(executed=True, success=True, exit_code=0).success


def test_report_rejects_false_success_and_round_trips(tmp_path: Path) -> None:
    repository = RepositoryInfo(
        root=tmp_path,
        source_files=1,
        test_files=0,
        config_files=1,
        total_file_bytes=100,
    )
    with pytest.raises(ValidationError, match="execution errors"):
        ReviewReport(
            repository=repository,
            mode=ReviewMode.FULL,
            status=ExecutionStatus.COMPLETED,
            errors=("scanner failed",),
            duration_ms=1,
        )
    with pytest.raises(ValidationError, match="failed tools"):
        ReviewReport(
            repository=repository,
            mode=ReviewMode.FULL,
            status=ExecutionStatus.COMPLETED,
            tool_results=(
                ToolResult(tool="ruff", success=False, error="failed", duration_ms=1),
            ),
            duration_ms=1,
        )
    report = ReviewReport(
        repository=repository,
        mode=ReviewMode.FULL,
        status=ExecutionStatus.PARTIAL,
        checked_files=("src/app.py",),
        findings=(Finding(**finding_data()),),
        errors=("scanner failed",),
        duration_ms=12,
    )
    assert ReviewReport.model_validate_json(report.model_dump_json()) == report
