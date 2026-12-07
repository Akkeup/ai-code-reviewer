# Architecture plan

The first vertical slice will scan a bounded set of Python files, pass selected context to a fake or explicitly authorized LLM provider, run a LangGraph workflow, verify locations, and produce a report. Later stages add static tools, specialist reviewers, skills, MCP, and the CLI.

```mermaid
flowchart LR
    Input --> Scanner --> Tools --> Reviewers --> Verification --> Report
    Verification -->|bounded retry| Reviewers
```

The scanner owns path validation and data limits. Tool adapters return structured results. Reviewers produce candidate findings. Verification checks file locations and evidence before the report distinguishes verified findings from unconfirmed hypotheses. A shared review state carries errors and limits. Network transmission and execution of reviewed code require explicit authorization.

Stage 01 uses a small immutable snapshot for file metadata. The scanner walks directories without following symlinks, asks Git whether paths are ignored, and validates every requested read again. It rejects over-limit repositories rather than silently truncating the inventory. Domain models for cross-component data remain a Stage 02 task.

Keep Pydantic models at component boundaries. Use sequential graph nodes initially; add parallel reducers only when needed. The report must accurately represent partial failures.

