# pyclickplc roadmap

What is still to do in this repo, in order. Work that crosses repos is in the ecosystem plan
(`ssweber.github.io/plan/README.md`, "Who owns what" and "Order by repo"). This file links to it and does not repeat it.
When an item lands, delete it.

Each item says what it needs: **nothing** (code only), **CLICK software**, **a real PLC**, or **Sam's
judgment**. Work that needs nothing is not queued behind work that needs Sam.

Branches: feature and refactor branches go into an always-releasable `main`. Since 2026-11-15 the session pushes
its branch and opens the PR. It squash-merges the PR when CI is green on the head commit, a fresh reviewer has
passed that commit, and nothing in the PR waits on Sam (his judgment, a CLICK check, a real PLC). The release
(tag and publish) stays Sam's.

## Open

None.

## Shelved

Sam ruled on 2026-11-28 that a CLICK edge case is fixed now only if pyclickplc writes wrong output or
crashes on an input that people actually write. When you are unsure, shelve it. Every other CLICK edge case
goes here, one line each, with the case and how to reproduce it. A shelved item gets no fix, no PLC round and
no question to Sam until Sam reviews the shelf.

- The Project.ini readers and `write_plc_name` rest on rules that no one has tested in CLICK. The planner ruled on 2026-11-18 that they get no CLICK runs. Repro: each rule is named in a comment in `project.py`.
- No one has tested how CLICK's nickname import reads a quoted 00h Text initial value. Repro: `write_csv` a TXT record whose initial value is `"\x00"`, which writes the cell `"\x00"` in quotes, then import the file in CLICK. An unmerged fix wrote 00h as an empty cell instead, because a CLICK PLC starts an empty Text address with 00h.
- `validate_initial_value` accepts a Text value of `"\r"`, because a PLC loads it when the value is written straight into the project. `write_csv` refuses it, and `initial_value_warning` returns a warning for it. Repro: `validate_initial_value("\r", DataType.TXT)` returns `(True, "")`.
- On Windows, when a client resets its connection before `ClickServer` accepts it, asyncio logs "Task exception was never retrieved" (WinError 64). It logs a ResourceWarning later, when the leaked socket is collected. The server keeps listening. The cause is in asyncio's `IocpProactor.accept`, and someone should report it to CPython. Repro: on the Proactor loop, set `SO_LINGER` to (1, 0) on a client socket, connect it and close it before the server accepts.
