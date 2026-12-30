# pyclickplc Documentation — Agent Context

## How to write the docs

Sentence style is in the Writing section of `../AGENTS.md`. These decisions are about what the docs contain.

- **Say what it does.** Do not use marketing words such as "powerful" or "elegant".
- **Code first.** Start with a working example and explain it afterwards. If the code is clear, do not restate it in prose.
- **One concept per section.** Keep paragraphs short and formatting minimal.
- **Simple to complex.** Every guide starts with the 80% use case and adds detail after that.
- **Real scenarios, not API walkthroughs.** Write "Read a temperature register", not "Step 1: call read()."
- **Link, don't repeat.** If the types guide explains types, link to it.
- **Keep internals out of the guides.** A guide shows how to use the library. The API Reference gives the exhaustive details.
- **Pick the best pattern.** Teach one way to do a thing in a section. Put the alternatives in the reference docs.

## Audience

The readers are engineers who know CLICK PLCs and are learning the Python library. They know PLC concepts (addresses, banks, registers, coils). They do not know pymodbus or asyncio internals.

## Key technical details

- Every read and write API takes and returns native Python types (bool, int, float, str). None of them exposes raw Modbus registers.
- Address strings are case-insensitive on input. Output is normalized (`x1` → `X001`, `ds1` → `DS1`).
- `ClickServer` simulates a CLICK PLC over Modbus TCP, so you need no hardware for development.
- XD/YD use display indexing (0..8).
