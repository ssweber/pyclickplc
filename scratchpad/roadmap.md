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

Sam's rule (2026-11-28): only wrong output or a crash in a form people actually write is fixed now. Every
other CLICK edge case goes here, one line each: the case and how to reproduce it. A shelved item gets no fix,
no PLC round and no question to Sam until the shelf is reviewed.

- The Project.ini readers and `write_plc_name` rest on rules no one has tested in CLICK. Repro: each rule is named in a comment in `project.py`.
- A quoted 00h Text initial value through CLICK's nickname import is untested. Repro: `write_csv` a TXT record whose initial value is `"\x00"`, then import the file in CLICK (the dropped 3ac53e0 wrote it as an empty cell).
- `validate_initial_value` accepts a Text value of `"\r"`, which `write_csv` refuses. Repro: `validate_initial_value("\r", DataType.TXT)` returns `(True, "")`.
- On Windows, a client that resets before `ClickServer` accepts it makes asyncio log "Task exception was never retrieved" (WinError 64) and a ResourceWarning; the server keeps listening, and the cause is in `IocpProactor.accept`. Repro: on the Proactor loop, connect and reset before the accept.
