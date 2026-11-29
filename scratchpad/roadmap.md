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

These items came from reviews whose findings were left for later.

- `write_plc_name` raises the generic `Cannot set the PLC name in {path}` when an indented line sits under
  a name section that has no Key1. The message should say what is wrong. Needs **nothing**.
- Add two steps to the pre-PR checklist in `.claude/bob/profile.md`. Run the socket and timing tests in a
  Linux container, because Linux sizes loopback buffers differently from Windows. Check for ResourceWarning
  by the warnings count in the pytest summary or with a gc at each teardown, because
  `-W error::ResourceWarning` misses a warning raised in `__del__`. Also wrap `profile.md` line 52, which
  is 115 columns. Needs **nothing**.
- Say in AGENTS.md why `.python-version` pins 3.13. Without it, uv builds a new worktree's venv on the
  newest CPython installed, and on 3.15 `make docs-check` fails because pyyaml has no 3.15 wheel. Needs
  **nothing**.
- On the Proactor loop, if an app cancels every asyncio task and then calls `ClickServer.stop()`, a client
  that asyncio is accepting at that moment can stay connected. 0.8.0 has the same gap. Needs **Sam's
  judgment** on whether it is worth a fix.
- `iter_address_slots` could take an optional `memory_type` filter. Add it only if pyrung asks. Needs
  **nothing**.
- In `tests/test_addresses.py`, `test_counts_match_banks` hard-codes 10 slots for XD and YD, and the name
  `test_banks_in_order_without_repeats` does not say that it also checks the order against `BANKS`. Needs
  **nothing**.

## Shelved

Sam ruled on 2026-11-28 that a CLICK edge case is fixed now only if pyclickplc writes wrong output or
crashes on an input that people actually write. When you are unsure, shelve it. Every other CLICK edge case
goes here, one line each, with the case and how to reproduce it. A shelved item gets no fix, no PLC round and
no question to Sam until Sam reviews the shelf.

- The Project.ini readers and `write_plc_name` rest on rules that no one has tested in CLICK. The planner ruled on 2026-11-18 that they get no CLICK runs. Repro: each rule is named in a comment in `project.py`.
- No one has tested how CLICK's nickname import reads a quoted 00h Text initial value. Repro: `write_csv` a TXT record whose initial value is `"\x00"`, which writes the cell `"\x00"` in quotes, then import the file in CLICK. An unmerged fix wrote 00h as an empty cell instead, because a CLICK PLC starts an empty Text address with 00h.
- `validate_initial_value` accepts a Text value of `"\r"`, because a PLC loads it when the value is written straight into the project. `write_csv` refuses it, and `initial_value_warning` returns a warning for it. Repro: `validate_initial_value("\r", DataType.TXT)` returns `(True, "")`.
- Several `ClickServer` answers were inferred and not tried on a PLC: FC05, FC15 and FC01 or FC02 on the Y gap coils in slots 2-8 (8272-8479); FC15 of more than one coil over X, including across a slot gap; FC05 or a one-coil FC15 to an X gap coil, which answers 02; and FC15 of more than one coil to T or CT, or past T2 or CT2. Repro: send each request to a CLICK PLC and to `ClickServer`, and compare the answers.
- `ClickServer` answers exception 03 to a request that is too short for FC 1-6, 15 or 16. No one knows what a CLICK PLC answers. Repro: send an FC03 request that has a start address and no count.
- `read_plc_data` expects 32 cells in the X1 and Y1 rows of a "Read Data from PLC" dump and 16 in each expansion row. Every dump that it was checked against came from a C2-03CPU. Repro: read a dump from another CPU model.
- No one has tested whether `write_plc_name` fails at `os.replace` while CLICK holds its temporary Project.ini open. Repro: call `write_plc_name` on the temporary Project.ini of a project that is open in CLICK.
- The system catalog does not list SD150, SC160 to SC171 or SD160 to SD163, although CLICK 4.00 lists them. Repro: the comment in `system/_nicknames.py`.
- On Windows, when a client resets its connection before `ClickServer` accepts it, asyncio logs "Task exception was never retrieved" (WinError 64). It logs a ResourceWarning later, when the leaked socket is collected. The server keeps listening. The cause is in asyncio's `IocpProactor.accept`, and someone should report it to CPython. Repro: on the Proactor loop, set `SO_LINGER` to (1, 0) on a client socket, connect it and close it before the server accepts.
