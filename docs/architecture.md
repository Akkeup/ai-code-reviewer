# Architecture plan

The first vertical slice will scan a bounded set of Python files, pass selected context to a fake or explicitly authorized LLM provider, run a LangGraph workflow, verify locations, and produce a report. Later stages add static tools, specialist reviewers, skills, MCP, and the CLI.

```mermaid
flowchart LR
    Input --> Scanner --> Tools --> Reviewers --> Verification --> Report
    Verification -->|bounded retry| Reviewers
```

The scanner owns path validation and data limits. Tool adapters return structured results. Reviewers produce candidate findings. Verification checks file locations and evidence before the report distinguishes verified findings from unconfirmed hypotheses. A shared review state carries errors and limits. Network transmission and execution of reviewed code require explicit authorization.

Stage 01 uses a small immutable snapshot for file metadata. The scanner walks directories without following symlinks, asks Git whether paths are ignored, and validates every requested read again. It rejects over-limit repositories rather than silently truncating the inventory.

Stage 02 defines immutable Pydantic contracts at component boundaries. The scanner's dataclasses remain local implementation details; later workflow code will convert them to `RepositoryInfo` and `SourceFile`. `Finding` keeps severity, confidence, and verification status independent. `ReviewReport` rejects a completed status when execution errors or failed tools are present. Models validate structure and invariants; report redaction belongs to the later reporting boundary.

Stage 03 intersects a NUL-delimited staged Git diff with the Python inventory. The analyzers independently read current worktree content through the scanner. Each invocation has a 15-second timeout and a 4 MB JSON parsing budget applied after stdout capture. Raw messages, snippets, fixes and stderr are excluded from results. Findings retain the starting line and rule ID. Ruff uses low severity and confidence 1.0 for the observed rule match; Bandit severity is preserved and low/medium/high confidence maps to 0.3/0.6/0.9. These are policy values, not calibrated probabilities of defects. Verification remains pending.

Keep Pydantic models at component boundaries. Use sequential graph nodes initially; add parallel reducers only when needed. The report must accurately represent partial failures.

