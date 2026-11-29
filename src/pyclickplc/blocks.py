"""Block tag parsing, matching, and range computation.

Provides BlockTag/BlockRange dataclasses, parsing functions, and multi-row
block operations for CLICK PLC address editors.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    pass


__all__ = [
    "HasComment",
    "BlockRange",
    "BlockTag",
    "StructuredBlockName",
    "parse_structured_block_name",
    "compose_structured_block_name",
    "parse_block_tag",
    "strip_block_tag",
    "format_block_tag",
    "is_block_name_available",
    "find_paired_tag_index",
    "compute_all_block_ranges",
    "validate_block_span",
]


class HasComment(Protocol):
    """Protocol for objects that have a comment and optional memory_type attribute."""

    comment: str
    memory_type: str | None


@dataclass
class BlockRange:
    """A matched block range with start/end indices and metadata.

    Represents a complete block from opening to closing tag (or self-closing).
    """

    start_idx: int
    end_idx: int  # Same as start_idx for self-closing tags
    name: str
    bg_color: str | None
    memory_type: str | None = None  # Memory type for filtering in interleaved views


@dataclass
class BlockTag:
    """Result of parsing a block tag from a comment.

    Block tags mark sections in the Address Editor:
    - <BlockName> - opening tag for a range
    - </BlockName> - closing tag for a range
    - <BlockName /> - self-closing tag for a singular point
    - <BlockName bg="#color"> - opening tag with background color
    """

    name: str | None
    tag_type: Literal["open", "close", "self-closing"] | None
    remaining_text: str
    bg_color: str | None


@dataclass(frozen=True)
class StructuredBlockName:
    """The parts of a block name that follows a structured naming convention.

    `parse_block_tag()` treats a block name as an opaque string. A caller that
    wants to read one of these conventions calls `parse_structured_block_name()`,
    which returns this class:
    - Semantic blocks: ``Base:block`` / ``Base:block(start=n)``
    - UDT fields: ``Base.field:udt``, or ``Base.field`` without the suffix
    - Named arrays: ``Base:named_array(count,stride)``
    """

    raw: str
    kind: Literal["plain", "udt", "named_array", "block"]
    base: str
    field: str | None = None
    count: int | None = None
    stride: int | None = None
    start: int | None = None


_STRUCTURED_IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
_UDT_BLOCK_NAME_RE = re.compile(
    rf"^(?P<base>{_STRUCTURED_IDENT})\.(?P<field>{_STRUCTURED_IDENT})(?::udt)?$"
)
_NAMED_ARRAY_BLOCK_NAME_RE = re.compile(
    rf"^(?P<base>{_STRUCTURED_IDENT}):named_array\((?P<count>[1-9][0-9]*),(?P<stride>[1-9][0-9]*)\)$"
)
_BLOCK_START_BLOCK_NAME_RE = re.compile(
    rf"^(?P<base>{_STRUCTURED_IDENT}):block\((?P<start>(?:0|[1-9][0-9]*|start=(?:0|[1-9][0-9]*)))\)$"
)
_BLOCK_PLAIN_RE = re.compile(rf"^(?P<base>{_STRUCTURED_IDENT}):block$")


def parse_structured_block_name(name: str) -> StructuredBlockName:
    """Parse a block name into its parts if it follows a structured naming convention.

    This function never raises. If *name* does not match a convention exactly,
    the result has ``kind="plain"``.
    """
    named_array_match = _NAMED_ARRAY_BLOCK_NAME_RE.fullmatch(name)
    if named_array_match is not None:
        return StructuredBlockName(
            raw=name,
            kind="named_array",
            base=named_array_match.group("base"),
            count=int(named_array_match.group("count")),
            stride=int(named_array_match.group("stride")),
        )

    udt_match = _UDT_BLOCK_NAME_RE.fullmatch(name)
    if udt_match is not None:
        return StructuredBlockName(
            raw=name,
            kind="udt",
            base=udt_match.group("base"),
            field=udt_match.group("field"),
        )

    block_start_match = _BLOCK_START_BLOCK_NAME_RE.fullmatch(name)
    if block_start_match is not None:
        start_token = block_start_match.group("start")
        if start_token.startswith("start="):
            start = int(start_token.split("=", maxsplit=1)[1])
        else:
            start = int(start_token)
        return StructuredBlockName(
            raw=name,
            kind="block",
            base=block_start_match.group("base"),
            start=start,
        )

    block_plain_match = _BLOCK_PLAIN_RE.fullmatch(name)
    if block_plain_match is not None:
        return StructuredBlockName(
            raw=name,
            kind="block",
            base=block_plain_match.group("base"),
        )

    return StructuredBlockName(raw=name, kind="plain", base=name)


def compose_structured_block_name(
    base: str,
    kind: Literal["plain", "udt", "named_array", "block"] = "plain",
    *,
    field: str | None = None,
    count: int | None = None,
    stride: int | None = None,
    start: int | None = None,
) -> str:
    """Compose a structured block name string from its components.

    Inverse of ``parse_structured_block_name()``.
    """
    if kind == "plain":
        return base
    if kind == "udt":
        if not field:
            raise ValueError("UDT kind requires a field name")
        return f"{base}.{field}:udt"
    if kind == "named_array":
        if count is None or stride is None:
            raise ValueError("Named array requires count and stride")
        return f"{base}:named_array({count},{stride})"
    if kind == "block":
        if start is not None:
            return f"{base}:block(start={start})"
        return f"{base}:block"
    raise ValueError(f"Unknown kind: {kind}")


def group_udt_block_names(names: Iterable[str]) -> dict[str, tuple[str, ...]]:
    """Group UDT field block names by base name.

    Returns:
        Mapping of ``Base`` -> ordered tuple of unique field names for tags
        that match ``Base.field``.
    """
    grouped: dict[str, list[str]] = {}
    for name in names:
        structured = parse_structured_block_name(name)
        if structured.kind != "udt" or structured.field is None:
            continue
        fields = grouped.setdefault(structured.base, [])
        if structured.field not in fields:
            fields.append(structured.field)

    return {base: tuple(fields) for base, fields in grouped.items()}


def _extract_bg_attribute(tag_content: str) -> tuple[str, str | None]:
    """Extract bg attribute from tag content.

    Args:
        tag_content: The content between < and > (e.g., 'Name bg="#FFCDD2"')

    Returns:
        Tuple of (name_part, bg_color)
        - name_part: Tag content with bg attribute removed
        - bg_color: The color value, or None if not present
    """
    import re

    # Look for bg="..." or bg='...'
    match = re.search(r'\s+bg=["\']([^"\']+)["\']', tag_content)
    if match:
        bg_color = match.group(1)
        # Remove the bg attribute from the tag content
        name_part = tag_content[: match.start()] + tag_content[match.end() :]
        return name_part.strip(), bg_color
    return tag_content, None


def _is_valid_tag_name(name: str) -> bool:
    """Check if a tag name is valid (not a mathematical expression).

    Valid names must contain at least one letter. This prevents expressions
    like '< 5 >' or '< 10 >' from being parsed as tags.

    Args:
        name: The potential tag name to check

    Returns:
        True if the name contains at least one letter
    """
    return any(c.isalpha() for c in name)


def _try_parse_tag_at(comment: str, start_pos: int) -> BlockTag | None:
    """Try to parse a block tag starting at the given position.

    Args:
        comment: The full comment string
        start_pos: Position of the '<' character

    Returns:
        BlockTag if valid tag found, None otherwise
    """
    end = comment.find(">", start_pos)
    if end == -1:
        return None

    tag_content = comment[start_pos + 1 : end]  # content between < and >

    # Empty tag <> is invalid
    if not tag_content or not tag_content.strip():
        return None

    # In "Level < 5 <Motor>" the first "<" is text. The tag starts at the last "<" before ">".
    if "<" in tag_content:
        return None

    # Calculate remaining text (text before + text after the tag)
    text_before = comment[:start_pos]
    text_after = comment[end + 1 :]
    remaining = text_before + text_after

    # Self-closing: <Name /> or <Name bg="..." />
    if tag_content.rstrip().endswith("/"):
        content_without_slash = tag_content.rstrip()[:-1].strip()
        name_part, bg_color = _extract_bg_attribute(content_without_slash)
        name = name_part.strip()
        if name and _is_valid_tag_name(name):
            return BlockTag(name, "self-closing", remaining, bg_color)
        return None

    # Closing: </Name> (no bg attribute on closing tags)
    if tag_content.startswith("/"):
        name = tag_content[1:].strip()
        if name and _is_valid_tag_name(name):
            return BlockTag(name, "close", remaining, None)
        return None

    # Opening: <Name> or <Name bg="...">
    name_part, bg_color = _extract_bg_attribute(tag_content)
    name = name_part.strip()
    if name and _is_valid_tag_name(name):
        return BlockTag(name, "open", remaining, bg_color)

    return None


def parse_block_tag(comment: str) -> BlockTag:
    """Parse block tag from anywhere in a comment.

    Block tags mark sections in the Address Editor:
    - <BlockName> - opening tag for a range (can have text before/after)
    - </BlockName> - closing tag for a range (can have text before/after)
    - <BlockName /> - self-closing tag for a singular point
    - <BlockName bg="#color"> - opening tag with background color
    - <BlockName bg="#color" /> - self-closing tag with background color

    The function searches for tags anywhere in the comment, not just at the start.
    Mathematical expressions like '< 5 >' are not parsed as tags.

    Args:
        comment: The comment string to parse

    Returns:
        BlockTag with name, tag_type, remaining_text, and bg_color
    """
    if not comment:
        return BlockTag(None, None, "", None)

    # Search for '<' anywhere in the comment
    pos = 0
    while True:
        start_pos = comment.find("<", pos)
        if start_pos == -1:
            break

        result = _try_parse_tag_at(comment, start_pos)
        if result is not None:
            return result

        # Try next '<' character
        pos = start_pos + 1

    return BlockTag(None, None, comment, None)


def get_block_type(comment: str) -> str | None:
    """Determine the type of block tag in a comment.

    Args:
        comment: The comment string to check

    Returns:
        'open' for <BlockName>, 'close' for </BlockName>,
        'self-closing' for <BlockName />, or None if not a block tag
    """
    return parse_block_tag(comment).tag_type


def is_block_tag(comment: str) -> bool:
    """Check if a comment contains a block tag of any type, anywhere in its text.

    Block tags mark sections in the Address Editor:
    - <BlockName> - opening tag for a range
    - </BlockName> - closing tag for a range
    - <BlockName /> - self-closing tag for a singular point

    Args:
        comment: The comment string to check

    Returns:
        True if the comment contains any type of block tag
    """
    return get_block_type(comment) is not None


def extract_block_name(comment: str) -> str | None:
    """Return the name of the first block tag in a comment.

    Args:
        comment: The comment string (e.g., "<Motor>Valve info", "</Motor>", "<Spare />")

    Returns:
        The block name (e.g., "Motor", "Spare"), or None if no tag
    """
    return parse_block_tag(comment).name


def strip_block_tag(comment: str) -> str:
    """Remove the first block tag from a comment and return the rest of the text.

    Args:
        comment: The comment string (e.g., "<Motor>Valve info")

    Returns:
        The text before and after the tag (e.g., "Valve info"), or the
        comment unchanged if it has no tag
    """
    if not comment:
        return ""
    block_tag = parse_block_tag(comment)
    if block_tag.tag_type is not None:
        return block_tag.remaining_text
    return comment


def format_block_tag(
    name: str,
    tag_type: Literal["open", "close", "self-closing"],
    bg_color: str | None = None,
) -> str:
    """Format a block tag string from its components.

    Args:
        name: The block name (e.g., "Motor", "Alarms")
        tag_type: "open", "close", or "self-closing"
        bg_color: Optional background color (e.g., "#FFCDD2", "Red")

    Returns:
        Formatted block tag string:
        - open: "<Name>" or "<Name bg=\"color\">"
        - close: "</Name>"
        - self-closing: "<Name />" or "<Name bg=\"color\" />"
    """
    bg_attr = f' bg="{bg_color}"' if bg_color else ""

    if tag_type == "self-closing":
        return f"<{name}{bg_attr} />"
    elif tag_type == "close":
        return f"</{name}>"
    else:  # open
        return f"<{name}{bg_attr}>"


# =============================================================================
# Multi-Row Block Operations
# =============================================================================


def get_all_block_names(rows: list[HasComment]) -> set[str]:
    """Get all unique block names from a list of rows.

    Scans all comments for block tags and extracts their names.
    Used for duplicate name validation.

    Args:
        rows: List of objects with .comment attribute

    Returns:
        Set of unique block names (case-sensitive)
    """
    names: set[str] = set()
    for row in rows:
        tag = parse_block_tag(row.comment)
        if tag.name:
            names.add(tag.name)
    return names


def is_block_name_available(
    name: str,
    rows: list[HasComment],
    exclude_addr_keys: set[int] | None = None,
) -> bool:
    """Check if a block name is available (not already in use).

    Args:
        name: The block name to check
        rows: List of objects with .comment and .addr_key attributes
        exclude_addr_keys: Optional set of addr_keys to exclude from check
            (used when renaming a block - excludes the block being renamed)

    Returns:
        True if the name is available, False if already in use
    """
    exclude = exclude_addr_keys or set()
    for row in rows:
        if hasattr(row, "addr_key") and row.addr_key in exclude:
            continue
        tag = parse_block_tag(row.comment)
        if tag.name == name:
            return False
    return True


def find_paired_tag_index(
    rows: Sequence[HasComment], row_idx: int, tag: BlockTag | None = None
) -> int | None:
    """Find the row index of the paired open/close block tag.

    Uses nesting depth to correctly match tags when there are multiple
    blocks with the same name (nested or separate sections).

    Only matches tags within the same memory_type (if available) to correctly
    handle interleaved views like T/TD where each type has its own tags.

    Args:
        rows: List of objects with .comment and optional .memory_type attributes
        row_idx: Index of the row containing the tag
        tag: Parsed BlockTag, or None to parse from rows[row_idx].comment

    Returns:
        Row index of the paired tag, or None if not found
    """
    if tag is None:
        tag = parse_block_tag(rows[row_idx].comment)

    if not tag.name or tag.tag_type == "self-closing":
        return None

    # Get memory type of source row (if available) for filtering
    source_type = getattr(rows[row_idx], "memory_type", None)

    if tag.tag_type == "open":
        # Search forward for matching close tag, respecting nesting
        depth = 1
        for i in range(row_idx + 1, len(rows)):
            # Skip rows with different memory type
            if source_type and getattr(rows[i], "memory_type", None) != source_type:
                continue
            other_tag = parse_block_tag(rows[i].comment)
            if other_tag.name == tag.name:
                if other_tag.tag_type == "open":
                    depth += 1
                elif other_tag.tag_type == "close":
                    depth -= 1
                    if depth == 0:
                        return i
    elif tag.tag_type == "close":
        # Search backward for matching open tag, respecting nesting
        depth = 1
        for i in range(row_idx - 1, -1, -1):
            # Skip rows with different memory type
            if source_type and getattr(rows[i], "memory_type", None) != source_type:
                continue
            other_tag = parse_block_tag(rows[i].comment)
            if other_tag.name == tag.name:
                if other_tag.tag_type == "close":
                    depth += 1
                elif other_tag.tag_type == "open":
                    depth -= 1
                    if depth == 0:
                        return i
    return None


def find_block_range_indices(
    rows: Sequence[HasComment], row_idx: int, tag: BlockTag | None = None
) -> tuple[int, int] | None:
    """Find the (start_idx, end_idx) range for a block tag.

    Uses nesting depth to correctly match tags when there are multiple
    blocks with the same name.

    Args:
        rows: List of objects with a .comment attribute
        row_idx: Index of the row containing the tag
        tag: Parsed BlockTag, or None to parse from rows[row_idx].comment

    Returns:
        Tuple of (start_idx, end_idx) inclusive, or None if tag is invalid
    """
    if tag is None:
        tag = parse_block_tag(rows[row_idx].comment)

    if not tag.name or not tag.tag_type:
        return None

    if tag.tag_type == "self-closing":
        return (row_idx, row_idx)

    if tag.tag_type == "open":
        paired_idx = find_paired_tag_index(rows, row_idx, tag)
        if paired_idx is not None:
            return (row_idx, paired_idx)
        # No close found - just the opening row
        return (row_idx, row_idx)

    if tag.tag_type == "close":
        paired_idx = find_paired_tag_index(rows, row_idx, tag)
        if paired_idx is not None:
            return (paired_idx, row_idx)
        # No open found - just the closing row
        return (row_idx, row_idx)

    return None


def compute_all_block_ranges(rows: Sequence[HasComment]) -> list[BlockRange]:
    """Compute all block ranges from a list of rows using stack-based matching.

    Correctly handles nested blocks and multiple blocks with the same name.
    Only matches open/close tags within the same memory_type to handle
    interleaved views like T/TD correctly.

    Args:
        rows: List of objects with .comment and optional .memory_type attributes

    Returns:
        List of BlockRange objects, sorted by start_idx
    """
    ranges: list[BlockRange] = []

    # Stack for tracking open tags: (memory_type, name) -> [(start_idx, bg_color), ...]
    # Using (memory_type, name) as key ensures T's <Timers> and TD's <Timers> are separate
    open_tags: dict[tuple[str | None, str], list[tuple[int, str | None]]] = {}

    for row_idx, row in enumerate(rows):
        tag = parse_block_tag(row.comment)
        if not tag.name:
            continue

        memory_type = getattr(row, "memory_type", None)
        stack_key = (memory_type, tag.name)

        if tag.tag_type == "self-closing":
            ranges.append(BlockRange(row_idx, row_idx, tag.name, tag.bg_color, memory_type))
        elif tag.tag_type == "open":
            if stack_key not in open_tags:
                open_tags[stack_key] = []
            open_tags[stack_key].append((row_idx, tag.bg_color))
        elif tag.tag_type == "close":
            if stack_key in open_tags and open_tags[stack_key]:
                start_idx, bg_color = open_tags[stack_key].pop()
                ranges.append(BlockRange(start_idx, row_idx, tag.name, bg_color, memory_type))

    # Handle unclosed tags as singular points
    for (mem_type, name), stack in open_tags.items():
        for start_idx, bg_color in stack:
            ranges.append(BlockRange(start_idx, start_idx, name, bg_color, mem_type))

    ranges.sort(key=lambda r: r.start_idx)
    return ranges


def validate_block_span(rows: list) -> tuple[bool, str | None]:
    """Validate that a block span doesn't cross memory type boundaries.

    Blocks should only contain addresses of the same memory type,
    with the exception of paired types (T+TD, CT+CTD) which are
    interleaved and can share blocks.

    Args:
        rows: List of objects with .memory_type attribute

    Returns:
        Tuple of (is_valid, error_message).
        - (True, None) if all rows have compatible memory types
        - (False, error_message) if rows span incompatible memory types
    """
    from .banks import INTERLEAVED_TYPE_PAIRS

    if not rows:
        return True, None

    # Get unique memory types in the selection
    memory_types = {row.memory_type for row in rows}

    if len(memory_types) == 1:
        return True, None

    # Check if it's a valid paired type combination
    if frozenset(memory_types) in INTERLEAVED_TYPE_PAIRS:
        return True, None

    types_str = ", ".join(sorted(memory_types))
    return False, f"Blocks cannot span multiple memory types ({types_str})"
