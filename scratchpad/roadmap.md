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

- `write_plc_name` raises the bare `Cannot set the PLC name in {path}` when the section that should hold
  the name (`[Sec20]` or `[PLCName]`) has no name key and its next line is indented. The function adds the
  key above that line, the line then reads as part of the name, and the read-back check fails. The message
  should say what is wrong. Needs **nothing**.
- Add two steps to the Gate section of `.claude/bob/profile.md`, so that a socket test that fails only on
  Linux, or a leaked socket, shows up before the PR is opened. Run the socket and timing tests in a Linux
  container, because Linux sizes loopback buffers differently from Windows. Check for ResourceWarning by
  the warnings count in the pytest summary or with a gc at each teardown, because
  `-W error::ResourceWarning` misses a warning raised in `__del__`. Also wrap `profile.md` line 52, which
  is 115 columns. Needs **nothing**.
- Say in AGENTS.md why `.python-version` pins 3.13. Without it, uv builds a new worktree's venv on the
  newest CPython installed, and on 3.15 `make docs-check` fails because pyyaml has no 3.15 wheel. Needs
  **nothing**.
- `iter_address_slots` could take an optional `memory_type` filter. Add it only if pyrung asks. Needs
  **nothing**.
- In `tests/test_addresses.py`, take the XD and YD count in `test_counts_match_banks` from
  `BANKS[...].display_max_addr` (8, plus XD0 and XD0u) in place of the literal 10. Needs **nothing**.

## Shelved

Sam ruled on 2026-11-28 that a CLICK edge case is fixed now only if pyclickplc writes wrong output or
crashes on an input that people actually write. When you are unsure, shelve it. Every other CLICK edge case
goes here, one line each, with the case and how to reproduce it. A shelved item gets no fix, no PLC round and
no question to Sam until Sam reviews the shelf.

- The Project.ini readers and `write_plc_name` rest on rules that no one has tested in CLICK. The planner ruled on 2026-11-18 that they get no CLICK runs. Repro: each rule is named in a comment in `project.py`.
- No one has tested how CLICK's nickname import reads a quoted 00h Text initial value. Repro: `write_csv` a TXT record whose initial value is `"\x00"`, which writes the cell `"\x00"` in quotes, then import the file in CLICK. An unmerged fix wrote 00h as an empty cell instead, because a CLICK PLC starts an empty Text address with 00h.
- `validate_initial_value` accepts a Text value of `"\r"`, because a PLC loads it when the value is written straight into the project. `write_csv` refuses it, and `initial_value_warning` returns a warning for it. Repro: `validate_initial_value("\r", DataType.TXT)` returns `(True, "")`.
- No one has tried the Y gap coils of slots 3 to 7 on a PLC. A gap coil is a coil between two slots that no address names. Only slots 1, 2 and 8 were tried. `ClickServer` stores an FC05 write there and returns it on FC01. Repro: FC05 then FC01 at coil 8304 on a CLICK PLC.
- No one has tried an FC02 read of a Y gap coil on a PLC. `ClickServer` returns the stored value. Repro: FC05 at coil 8240, then FC02 at 8240, on a CLICK PLC.
- No one has tried an X gap coil of slots 2 to 8 on a PLC. Only slot 1 was tried. `ClickServer` stores the write. Repro: FC05 then FC01 at coil 80 on a CLICK PLC.
- No one has tried FC15 of more than one coil to T or CT on a PLC. `ClickServer` stores every coil. Repro: FC15 of two coils at T1 (coil 45056), then FC01, on a CLICK PLC.
- Of the T and CT coils, only T1, T2, CT1 and CT2 were tried on a PLC. `ClickServer` stores a write to any of them. Repro: FC05 then FC01 at T3 (coil 45058) on a CLICK PLC.
- `ClickServer` answers FC06 by echoing the request. In every PLC run so far, the value that the PLC read back equalled the request, so the runs cannot tell an echo from a read-back. Repro: FC06 to a DS address that the PLC program overwrites each scan, then compare the reply with the request.
- `ClickServer` answers FC05 by echoing the request, even when the provider stores a different value. That follows the Modbus spec, and no one has tried it on a PLC. Repro: FC05 to a C coil that the PLC program overwrites each scan, then compare the reply with the request.
- `ClickServer` refuses a write to any register from 57873 to 61439, between YD8 and SD1, with 02. A CLICK PLC was tried only with a read at 57873. Repro: FC06 at 57873 on a CLICK PLC.
- `ClickServer` refuses a read from 57362 to 57855 (between XD8 and YD0) and from 57874 to 61439 (between YD8 and SD1) with 02. It answers a read at 57361 or 57873 with 0. A CLICK PLC was tried only at 57361 and 57873. Repro: FC04 at 57362 and FC03 at 57874 on a CLICK PLC.
- `ClickServer` answers exception 03 to a request that is too short for FC 1-6, 15 or 16. No one knows what a CLICK PLC answers. Repro: send an FC03 request that has a start address and no count.
- `read_plc_data` expects 32 cells in the X1 and Y1 rows of a "Read Data from PLC" dump and 16 in each expansion row. Every dump that it was checked against came from a C2-03CPU. Repro: read a dump from another CPU model.
- No one has tested whether `write_plc_name` fails at `os.replace` while CLICK holds its temporary Project.ini open. Repro: call `write_plc_name` on the temporary Project.ini of a project that is open in CLICK.
- The system catalog does not list SD150, SC160 to SC171 or SD160 to SD163, although CLICK 4.00 lists them. Repro: `canonical_system_nickname("SD", 150)` returns None.
- On Windows, asyncio's default loop is the Proactor loop. On that loop, if an app cancels every asyncio task and then calls `ClickServer.stop()`, a client that asyncio is still accepting can stay connected. The client is held inside asyncio's own accept and never reaches `ClickServer`. 0.8.0 had the same gap on both loops. Repro: none that is reliable. The client must be caught at one step of asyncio's accept. Won't fix (Sam, 2026-11-29). Do not reopen it when the shelf is reviewed.
- On Windows, when a client resets its connection before `ClickServer` accepts it, asyncio logs "Task exception was never retrieved" (WinError 64). It logs a ResourceWarning later, when the leaked socket is collected. The server keeps listening. The cause is in asyncio's `IocpProactor.accept`, and someone should report it to CPython. Repro: on the Proactor loop, set `SO_LINGER` to (1, 0) on a client socket, connect it and close it before the server accepts.
