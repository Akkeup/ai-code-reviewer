# AI Code Reviewer

A planned Python code review tool using deterministic checks and bounded AI agents.

Stage 00 provides package metadata, test and lint configuration, and architecture documentation. The scanner, workflow, agents, MCP integration, and CLI are not implemented yet.

## Development setup

Use Python 3.12. Create a virtual environment, then install the project dependencies from `requirements.txt` and the package in editable mode.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e .
.venv/bin/python -m pytest
.venv/bin/ruff check .
```

