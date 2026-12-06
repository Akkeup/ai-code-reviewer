# Architecture plan

The first vertical slice will scan a bounded set of Python files, pass selected context to a fake or explicitly authorized LLM provider, run a LangGraph workflow, verify locations, and produce a report. Later stages add static tools, specialist reviewers, skills, MCP, and the CLI.

```mermaid
flowchart LR
    Input --> Scanner --> Tools --> Reviewers --> Verification --> Report
    Verification -->|bounded retry| Reviewers
```

The scanner owns path validation and data limits. Tool adapters return structured results. Reviewers produce candidate findings. Verification checks file locations and evidence before the report distinguishes verified findings from unconfirmed hypotheses. A shared review state carries errors and limits. Network transmission and execution of reviewed code require explicit authorization.

Keep Pydantic models at component boundaries. Use sequential graph nodes initially; add parallel reducers only when needed. The report must accurately represent partial failures.

