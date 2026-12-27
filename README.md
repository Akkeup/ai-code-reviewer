# AI Code Reviewer

[Русский](#русский) · [English](#english)

## Русский

AI Code Reviewer — разрабатываемый инструмент для проверки Python-репозиториев с помощью детерминированных проверок и ограниченных по ресурсам ИИ-агентов.

**Текущее состояние:** завершены этапы 00–03. Работают сканер, модели данных и адаптеры Git, Ruff и Bandit. Рабочий процесс LangGraph, агенты, MCP и CLI пока не реализованы. Подробности в [docs/progress.md](docs/progress.md).

Модели задают контракты репозитория, исходного файла, расположения замечания, результата инструмента и тестов, настроек ревью и отчёта. Критичность, уверенность и статус верификации хранятся отдельно. Публичный экспорт отчёта пока не реализован; до него потребуется удалять секреты из доказательств и ошибок.

### Сканер репозитория

`RepositoryScanner` принимает путь к корню локального рабочего дерева Git. Метод `scan()` возвращает списки исходных Python-файлов, тестов и конфигурационных файлов, а также число просмотренных элементов и общий размер отобранных файлов. Метод `read_lines(path, start, end)` читает включительный диапазон строк UTF-8. Путь к файлу задаётся относительно корня репозитория.

Сканер учитывает `.gitignore` через фиксированные команды Git без изменения репозитория. Он исключает символические ссылки, типичные каталоги окружений и кэша, файлы с характерными именами секретов, слишком большие, двоичные и не кодированные в UTF-8 файлы. Лимиты по умолчанию: 10 000 элементов каталогов, 2 000 отобранных файлов, 256 КБ на файл, 10 МБ суммарно и 200 строк за одно чтение. При превышении лимита репозитория возникает `ScanError`; неполный список не выдаётся как полный.

Фильтрация имён не обнаруживает секреты внутри обычных исходных файлов. Перед отправкой кода модели и формированием отчётов потребуются отдельные защитные проверки. Сканирование недоверенного репозитория следует выполнять в ограниченном локальном окружении.

### Локальные проверки

`staged_python(scanner.scan())` выбирает добавленные и изменённые Python-файлы из индекса Git, прошедшие фильтры сканера. `analyze(scanner, "app.py", "ruff")` или `analyze(scanner, "app.py", "bandit")` проверяет текущий файл **на диске** через stdin. При частичной индексации результат может отличаться от проверки будущего коммита. Обе функции доступны в `ai_reviewer.tools`.

`success=True` означает, что анализ завершился. Проверьте `findings` отдельно. Замечания ожидают верификации. Запуск из временного каталога не обеспечивает полной изоляции.

### Установка и проверки

Нужен Python 3.12. Создайте виртуальное окружение и установите зависимости из `requirements.txt` и пакет в режиме разработки:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e .
.venv/bin/python -m pytest
.venv/bin/ruff check .
```

## English

AI Code Reviewer is a work-in-progress tool for reviewing Python repositories with deterministic checks and resource-bounded AI agents.

**Current status:** stages 00–03 are complete. The scanner, data models and Git, Ruff and Bandit adapters are available. The LangGraph workflow, agents, MCP integration, and CLI are not implemented yet. See [docs/progress.md](docs/progress.md) for actual progress.

The models define contracts for repository metadata, source files, finding locations, tool and test results, review settings, and reports. Severity, confidence, and verification status remain separate. Public report export is not implemented yet; evidence and errors will require secret redaction before export.

### Repository scanner

`RepositoryScanner` accepts the root of a local Git worktree. `scan()` returns Python source files, test files, configuration files, the number of entries examined, and the total size of selected files. `read_lines(path, start, end)` reads an inclusive UTF-8 line range. File paths are relative to the worktree root.

The scanner follows `.gitignore` through fixed, read-only Git commands. It excludes symlinks, common environment and cache directories, filenames suggestive of secrets, oversized files, and binary or non-UTF-8 files. Default limits are 10,000 directory entries, 2,000 selected files, 256 KB per file, 10 MB in total, and 200 lines per read. An exceeded repository limit raises `ScanError`; an incomplete inventory is never presented as complete.

Filename filtering does not detect secrets inside ordinary source files. Separate safeguards will be needed before sending code to a model or generating reports. Scan untrusted repositories in a constrained local environment.

### Local checks

`staged_python(scanner.scan())` selects staged additions and modifications from the scanner's Python inventory. `analyze(scanner, "app.py", "ruff")` or `analyze(scanner, "app.py", "bandit")` checks the current **worktree** file via stdin. With partial staging the result may differ from checking the next commit. Both functions live in `ai_reviewer.tools`.

`success=True` means analysis completed. Inspect `findings` separately. Diagnostics await verification. A temporary working directory is not a sandbox.

### Setup and checks

Use Python 3.12. Create a virtual environment, then install dependencies from `requirements.txt` and the package in editable mode:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e .
.venv/bin/python -m pytest
.venv/bin/ruff check .
```
