# pyclickplc Agent Guidance

`pyclickplc` is a shared library for AutomationDirect CLICK PLCs: bank definitions, address parsing, Modbus mapping, an async Modbus TCP client and server, and readers/writers for CLICK's files (nickname CSV, DataView CDV, PLC data dumps, Project.ini). ClickNick, pyrung and standalone tools consume it, so a change to output bytes or exceptions is a change for them.

GitHub issues track current work. Read the issue with `gh issue view N`. The pull request that finishes it says `Closes #N`. The [shelved CLICK cases](scratchpad/roadmap.md) are for reference.

## Commands

`.python-version` pins local worktrees to Python 3.13. The lockfile has no PyYAML wheel for
CPython 3.15 on Windows. On that version the docs build may need a C compiler. CI selects
its own Python versions.

- **Install**: `uv sync --all-extras --dev`
- **All (install + lint + test)**: `make`
- **Test**: `make test` (`uv run pytest`)
- **Single test**: `uv run pytest tests/test_addresses.py::TestParseAddress::test_xd_yd_returns_mdb -v`
- **Lint**: `make lint` (codespell, `ruff check --fix`, `ruff format`, `ty check`). It edits files.
- **Build**: `make build`
- **Multi-branch work**: the bob plugin's `/bob` skill (builders and a fresh reviewer per branch, worktrees, bounded test runs). This repo's settings for it are in `.claude/bob/`.

## Architecture

PLC knowledge and Modbus protocol are separate layers joined by bank name:

- `banks.py` (no internal deps): `BankConfig`, `BANKS`, `DataType`, sparse `valid_ranges` for X/Y.
- `modbus.py` (banks, `_cp1252`): `ModbusMapping`, `MODBUS_MAPPINGS`, `plc_to_modbus` / `modbus_to_plc`, register pack/unpack.

Other modules and their internal imports:

| Module | Purpose | Imports |
|---|---|---|
| `addresses.py` | `parse_address`, `format_address_display`, XD/YD helpers | banks |
| `_cp1252.py` | the nickname CSV codec (`CSV_ENCODING`, registered on import), `first_non_cp1252_char`, and the map between a TXT byte and its character | — |
| `validation.py` | nickname, comment, initial-value, runtime-value and PLC/DataView name checks | `_cp1252`, banks |
| `blocks.py` | BlockTag parsing in comments | — |
| `nicknames.py` | nickname CSV (`read_csv`, `write_csv`) | `_cp1252`, addresses, banks |
| `dataview.py` | DataView `.cdv` (UTF-16 LE CSV) | `_cp1252`, addresses, banks, validation |
| `plcdata.py` | "Read Data from PLC" CSV dumps | `_cp1252`, addresses, banks |
| `project.py` | modules, channels, I/O layout and PLC name from Project.ini; `write_plc_name` | addresses, `_module_catalog`, validation |
| `client.py` | `ClickClient` (async, pymodbus) | `_cp1252`, addresses, banks, modbus, nicknames, validation |
| `modbus_service.py` | `ModbusService`, a sync wrapper over `ClickClient` for UIs | addresses, banks, client, modbus, validation |
| `server.py` | `ClickServer` (asyncio, no pymodbus), `DataProvider`, `MemoryDataProvider` | `_cp1252`, addresses, banks, modbus, validation |
| `server_tui.py` | terminal UI for `ClickServer` | server |
| `system/` | CLICK system-address nicknames (SC/SD) | — |

### Addresses

`parse_address()` returns `(memory_type, mdb_address)` and `format_address_display()` reverses it. Use these two everywhere. Do not parse or format addresses by hand. For XD and YD, `mdb_address` is not the number in the address. `XD0` is 0, `XD0u` is 1, and `XD1` to `XD8` are 2 to 16 in steps of 2. `xd_yd_display_to_mdb()` does this conversion (`XD1` → 2, `XD0u` → 1).

### Modbus mapping

`plc_to_modbus(bank, index)` is `base + index` for 0-based banks (XD/YD), `base + (index - 1) // 2` for TXT (two characters per register), and `base + width * (index - 1)` for other 1-based banks. X/Y are sparse coil banks with slot-based offsets.

## Conventions

- File output must match CLICK byte for byte (encoding, BOM, line ends, quoting). Test against a CLICK-written fixture.
- `DataType` is the single source of truth for PLC types; Modbus properties derive from it.
- A name in a module's `__all__` is public, and renaming or removing it is a breaking change. Code in ClickNick's and pyrung's `src/` imports only public names from pyclickplc.
- Dataclasses are `frozen=True`, except the editing models `BlockRange`, `BlockTag`, `DataViewRecord` and `DataViewFile`.
- Only `ClickClient` uses `pymodbus`, at `>=3.12,<4` (see `pyproject.toml`). `server.py` and `server_tui.py` import no pymodbus. `ClickServer` reads and answers Modbus TCP frames itself on asyncio, and `tests/test_server.py` checks the imports. CI also runs the suite on pymodbus 3.12.0, the lowest version that `pyproject.toml` allows.
- Tests in `tests/` mirror source modules. pytest also collects from `src/` (`python_files = ["*.py"]`), and async tests need no decorator (`asyncio_mode = "auto"`).
- src layout; Python 3.11+ (see `.github/workflows/ci.yml` for the test matrix); ruff line length 100.

## Writing

Prose in this repo follows the `writing` skill in the bob plugin (`/bob:writing`, or `skills/writing/SKILL.md` in https://github.com/ssweber/bob). Read it before you write a commit message, a changelog entry, docs, a docstring, a comment or a message. The rules below are only the ones specific to this repo.

- A CHANGELOG entry is for a user who is deciding whether to upgrade. Leave out internal names and fixes to unreleased work.
- The skill gives the CHANGELOG layout: the summary, the headings and their order, and the length of an entry. pyclickplc is a library, so an entry has three sentences at most.
- An entry says what pyclickplc does now and what the last release did. It does not record what CLICK was seen to do or how you found out.
- Put a narrow edge case in a test, not in a paragraph of the changelog. Do not open a guide with an edge case.
