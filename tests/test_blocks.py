"""Tests for pyclickplc.blocks — block tag parsing and matching."""

from dataclasses import dataclass

import pytest

from pyclickplc.blocks import (
    BlockRange,
    BlockTag,
    compose_structured_block_name,
    compute_all_block_ranges,
    extract_block_name,
    find_block_range_indices,
    find_paired_tag_index,
    format_block_tag,
    get_block_type,
    group_udt_block_names,
    is_block_tag,
    parse_block_tag,
    parse_structured_block_name,
    strip_block_tag,
    validate_block_span,
)


class TestParseBlockTag:
    """Tests for parse_block_tag()."""

    def test_empty_comment(self):
        result = parse_block_tag("")
        assert result == BlockTag(None, None, "", None)

    def test_no_tag(self):
        result = parse_block_tag("Just a comment")
        assert result.name is None
        assert result.tag_type is None
        assert result.remaining_text == "Just a comment"

    def test_opening_tag(self):
        result = parse_block_tag("<Motor>")
        assert result.name == "Motor"
        assert result.tag_type == "open"
        assert result.remaining_text == ""
        assert result.bg_color is None

    def test_opening_tag_with_text_after(self):
        result = parse_block_tag("<Motor>Valve controls")
        assert result.name == "Motor"
        assert result.tag_type == "open"
        assert result.remaining_text == "Valve controls"

    def test_closing_tag(self):
        result = parse_block_tag("</Motor>")
        assert result.name == "Motor"
        assert result.tag_type == "close"
        assert result.remaining_text == ""

    def test_closing_tag_with_text_after(self):
        result = parse_block_tag("</Motor>end of section")
        assert result.name == "Motor"
        assert result.tag_type == "close"
        assert result.remaining_text == "end of section"

    def test_self_closing_tag(self):
        result = parse_block_tag("<Spare />")
        assert result.name == "Spare"
        assert result.tag_type == "self-closing"
        assert result.remaining_text == ""

    def test_self_closing_no_space(self):
        result = parse_block_tag("<Spare/>")
        assert result.name == "Spare"
        assert result.tag_type == "self-closing"

    def test_opening_with_bg_color(self):
        result = parse_block_tag('<Motor bg="#FFCDD2">')
        assert result.name == "Motor"
        assert result.tag_type == "open"
        assert result.bg_color == "#FFCDD2"

    def test_opening_with_bg_single_quotes(self):
        result = parse_block_tag("<Motor bg='Red'>")
        assert result.name == "Motor"
        assert result.tag_type == "open"
        assert result.bg_color == "Red"

    def test_self_closing_with_bg(self):
        result = parse_block_tag('<Spare bg="Blue" />')
        assert result.name == "Spare"
        assert result.tag_type == "self-closing"
        assert result.bg_color == "Blue"

    def test_closing_tag_no_bg(self):
        """A closing tag with a bg attribute still parses as a closing tag."""
        result = parse_block_tag('</Motor bg="Red">')
        assert result.tag_type == "close"

    def test_name_with_spaces(self):
        result = parse_block_tag("<Alm Bits>")
        assert result.name == "Alm Bits"
        assert result.tag_type == "open"

    def test_unclosed_angle_bracket(self):
        result = parse_block_tag("<Motor")
        assert result.name is None
        assert result.tag_type is None

    def test_empty_tag(self):
        result = parse_block_tag("<>")
        assert result.name is None
        assert result.tag_type is None

    def test_whitespace_only_tag(self):
        result = parse_block_tag("<   >")
        assert result.name is None
        assert result.tag_type is None

    def test_opening_tag_after_text(self):
        result = parse_block_tag("Leading text<Motor>")
        assert result.name == "Motor"
        assert result.tag_type == "open"
        assert result.remaining_text == "Leading text"

    def test_closing_tag_after_text(self):
        result = parse_block_tag("Leading text </Motor>")
        assert result.name == "Motor"
        assert result.tag_type == "close"
        assert result.remaining_text == "Leading text "

    def test_self_closing_tag_after_text(self):
        result = parse_block_tag("Leading text <Motor />")
        assert result.name == "Motor"
        assert result.tag_type == "self-closing"
        assert result.remaining_text == "Leading text "

    def test_tag_in_middle_of_text(self):
        result = parse_block_tag("Before <Motor> After")
        assert result.name == "Motor"
        assert result.remaining_text == "Before  After"

    def test_mathematical_inequality_not_a_tag(self):
        """Angle brackets used for comparisons should not be parsed as tags."""
        text = "The range can be Min < 5 > Max"
        result = parse_block_tag(text)
        assert result.name is None
        assert result.tag_type is None
        assert result.remaining_text == text

    @pytest.mark.parametrize(
        ("comment", "name", "tag_type", "remaining", "bg"),
        [
            ("Level < 5 <Motor>", "Motor", "open", "Level < 5 ", None),
            ("Level < 5 </Motor>", "Motor", "close", "Level < 5 ", None),
            ("Level < 5 <Motor />", "Motor", "self-closing", "Level < 5 ", None),
            ('Level < 5 <Motor bg="#FFCDD2">', "Motor", "open", "Level < 5 ", "#FFCDD2"),
            ('Level < 5 <Motor bg="#FFCDD2" />', "Motor", "self-closing", "Level < 5 ", "#FFCDD2"),
            ("a < b < c <Motor> after", "Motor", "open", "a < b < c  after", None),
        ],
    )
    def test_less_than_in_text_before_tag(self, comment, name, tag_type, remaining, bg):
        """A "<" in the text before a tag is text, not the start of the tag."""
        result = parse_block_tag(comment)
        assert result == BlockTag(name, tag_type, remaining, bg)
        assert strip_block_tag(comment) == remaining

    def test_less_than_without_tag_is_text(self):
        text = "Level < 5 and Speed < 10"
        assert parse_block_tag(text) == BlockTag(None, None, text, None)


class TestHelperFunctions:
    """Tests for is_block_tag, get_block_type, extract_block_name, strip_block_tag."""

    def test_is_block_tag_open(self):
        assert is_block_tag("<Motor>") is True

    def test_is_block_tag_close(self):
        assert is_block_tag("</Motor>") is True

    def test_is_block_tag_self_closing(self):
        assert is_block_tag("<Spare />") is True

    def test_is_block_tag_not_tag(self):
        assert is_block_tag("Just a comment") is False

    def test_is_block_tag_with_surrounding_text(self):
        assert is_block_tag("Text then <Motor>") is True
        assert is_block_tag("<Motor> then text") is True
        assert is_block_tag("Inequality < 5 > 2") is False

    def test_get_block_type_open(self):
        assert get_block_type("<Motor>") == "open"

    def test_get_block_type_close(self):
        assert get_block_type("</Motor>") == "close"

    def test_get_block_type_self_closing(self):
        assert get_block_type("<Spare />") == "self-closing"

    def test_get_block_type_none(self):
        assert get_block_type("comment") is None

    def test_extract_block_name(self):
        assert extract_block_name("<Motor>") == "Motor"
        assert extract_block_name("</Motor>") == "Motor"
        assert extract_block_name("<Spare />") == "Spare"
        assert extract_block_name("no tag") is None

    def test_strip_block_tag_open(self):
        assert strip_block_tag("<Motor>Valve info") == "Valve info"

    def test_strip_block_tag_close(self):
        assert strip_block_tag("</Motor>end") == "end"

    def test_strip_block_tag_self_closing(self):
        assert strip_block_tag("<Spare />") == ""

    def test_strip_block_tag_no_tag(self):
        assert strip_block_tag("just comment") == "just comment"

    def test_strip_block_tag_empty(self):
        assert strip_block_tag("") == ""

    def test_strip_block_tag_middle(self):
        assert strip_block_tag("Before <Motor> After") == "Before  After"

    def test_strip_block_tag_with_inequality(self):
        text = "Value < 10"
        assert strip_block_tag(text) == text


class TestOpaqueStructuredNames:
    """BlockTag.name should remain an opaque string."""

    def test_structured_names_round_trip(self):
        names = [
            "Base.field",
            "Base.field:udt",
            "Base:named_array(2,3)",
            "Base:block",
            "Base:block(5)",
            "Base:block(start=5)",
        ]

        for name in names:
            open_comment = format_block_tag(name, "open")
            close_comment = format_block_tag(name, "close")
            self_closing_comment = format_block_tag(name, "self-closing")

            assert parse_block_tag(open_comment).name == name
            assert parse_block_tag(close_comment).name == name
            assert parse_block_tag(self_closing_comment).name == name

            assert extract_block_name(open_comment) == name
            assert extract_block_name(close_comment) == name
            assert extract_block_name(self_closing_comment) == name


class TestStructuredBlockNameHelpers:
    """Tests for opt-in structured block-name parsing helpers."""

    def test_parse_structured_block_name_udt(self):
        parsed = parse_structured_block_name("Alarm.id")
        assert parsed.kind == "udt"
        assert parsed.base == "Alarm"
        assert parsed.field == "id"

    def test_parse_structured_block_name_udt_with_suffix(self):
        parsed = parse_structured_block_name("Motor.Speed:udt")
        assert parsed.kind == "udt"
        assert parsed.base == "Motor"
        assert parsed.field == "Speed"

    def test_parse_structured_block_name_named_array(self):
        parsed = parse_structured_block_name("AlarmPacked:named_array(2,3)")
        assert parsed.kind == "named_array"
        assert parsed.base == "AlarmPacked"
        assert parsed.count == 2
        assert parsed.stride == 3

    def test_parse_structured_block_name_block_start(self):
        parsed = parse_structured_block_name("WordBank:block(start=5)")
        assert parsed.kind == "block"
        assert parsed.base == "WordBank"
        assert parsed.start == 5

    def test_parse_structured_block_name_block_plain(self):
        parsed = parse_structured_block_name("Alarms:block")
        assert parsed.kind == "block"
        assert parsed.base == "Alarms"
        assert parsed.start is None

    def test_parse_structured_block_name_plain_fallback(self):
        parsed = parse_structured_block_name("Alarm.bad-name")
        assert parsed.kind == "plain"
        assert parsed.base == "Alarm.bad-name"

    def test_compose_plain(self):
        assert compose_structured_block_name("Motor") == "Motor"

    def test_compose_udt(self):
        assert compose_structured_block_name("Motor", "udt", field="Speed") == "Motor.Speed:udt"

    def test_compose_named_array(self):
        name = compose_structured_block_name("Ch", "named_array", count=2, stride=3)
        assert name == "Ch:named_array(2,3)"

    def test_compose_block_no_start(self):
        assert compose_structured_block_name("Alarms", "block") == "Alarms:block"

    def test_compose_block_with_start(self):
        name = compose_structured_block_name("Alarms", "block", start=0)
        assert name == "Alarms:block(start=0)"

    def test_compose_udt_missing_field_raises(self):
        with pytest.raises(ValueError, match="field"):
            compose_structured_block_name("Motor", "udt")

    def test_compose_named_array_missing_args_raises(self):
        with pytest.raises(ValueError, match="count and stride"):
            compose_structured_block_name("Ch", "named_array", count=2)

    def test_compose_roundtrip_udt(self):
        composed = compose_structured_block_name("Motor", "udt", field="Speed")
        parsed = parse_structured_block_name(composed)
        assert parsed.kind == "udt"
        assert parsed.base == "Motor"
        assert parsed.field == "Speed"

    def test_compose_roundtrip_named_array(self):
        composed = compose_structured_block_name("Ch", "named_array", count=2, stride=3)
        parsed = parse_structured_block_name(composed)
        assert parsed.kind == "named_array"
        assert parsed.base == "Ch"
        assert parsed.count == 2
        assert parsed.stride == 3

    def test_compose_roundtrip_block_start(self):
        composed = compose_structured_block_name("Alarms", "block", start=5)
        parsed = parse_structured_block_name(composed)
        assert parsed.kind == "block"
        assert parsed.base == "Alarms"
        assert parsed.start == 5

    def test_compose_roundtrip_block_no_start(self):
        composed = compose_structured_block_name("Alarms", "block")
        parsed = parse_structured_block_name(composed)
        assert parsed.kind == "block"
        assert parsed.base == "Alarms"
        assert parsed.start is None

    def test_group_udt_block_names(self):
        grouped = group_udt_block_names(
            [
                "Alarm.id",
                "Alarm.On",
                "Alarm.id",
                "AlarmPacked:named_array(2,3)",
                "WordBank:block(5)",
                "Pump.state",
            ]
        )
        assert grouped == {
            "Alarm": ("id", "On"),
            "Pump": ("state",),
        }

    def test_group_udt_block_names_with_suffix(self):
        grouped = group_udt_block_names(["Motor.Speed:udt", "Motor.Running:udt"])
        assert grouped == {"Motor": ("Speed", "Running")}


# Helper dataclass for testing matching functions
@dataclass
class MockRow:
    comment: str
    memory_type: str | None = None


class TestFindPairedTagIndex:
    """Tests for find_paired_tag_index()."""

    def test_simple_open_close(self):
        rows = [
            MockRow("<Block>"),
            MockRow("middle"),
            MockRow("</Block>"),
        ]
        assert find_paired_tag_index(rows, 0) == 2
        assert find_paired_tag_index(rows, 2) == 0

    def test_self_closing_no_pair(self):
        rows = [MockRow("<Spare />")]
        assert find_paired_tag_index(rows, 0) is None

    def test_nested_blocks_same_name(self):
        rows = [
            MockRow("<Block>"),  # 0 -> 5
            MockRow("<Block>"),  # 1 -> 3
            MockRow("inner"),
            MockRow("</Block>"),  # 3 <- 1
            MockRow("outer"),
            MockRow("</Block>"),  # 5 <- 0
        ]
        assert find_paired_tag_index(rows, 0) == 5
        assert find_paired_tag_index(rows, 1) == 3
        assert find_paired_tag_index(rows, 3) == 1
        assert find_paired_tag_index(rows, 5) == 0

    def test_unmatched_open(self):
        rows = [MockRow("<Block>"), MockRow("no close")]
        assert find_paired_tag_index(rows, 0) is None

    def test_unmatched_close(self):
        rows = [MockRow("no open"), MockRow("</Block>")]
        assert find_paired_tag_index(rows, 1) is None

    def test_memory_type_filtering(self):
        rows = [
            MockRow("<Timers>", "T"),
            MockRow("T data", "T"),
            MockRow("<Timers>", "TD"),
            MockRow("TD data", "TD"),
            MockRow("</Timers>", "TD"),
            MockRow("</Timers>", "T"),
        ]
        assert find_paired_tag_index(rows, 0) == 5
        assert find_paired_tag_index(rows, 2) == 4


class TestFindBlockRangeIndices:
    """Tests for find_block_range_indices()."""

    def test_open_tag_range(self):
        rows = [
            MockRow("<Block>"),
            MockRow("data"),
            MockRow("</Block>"),
        ]
        assert find_block_range_indices(rows, 0) == (0, 2)

    def test_close_tag_range(self):
        rows = [
            MockRow("<Block>"),
            MockRow("data"),
            MockRow("</Block>"),
        ]
        assert find_block_range_indices(rows, 2) == (0, 2)

    def test_self_closing_range(self):
        rows = [MockRow("<Spare />")]
        assert find_block_range_indices(rows, 0) == (0, 0)

    def test_unmatched_open_singular(self):
        rows = [MockRow("<Block>"), MockRow("no close")]
        assert find_block_range_indices(rows, 0) == (0, 0)

    def test_no_tag(self):
        rows = [MockRow("just comment")]
        assert find_block_range_indices(rows, 0) is None


class TestComputeAllBlockRanges:
    """Tests for compute_all_block_ranges()."""

    def test_empty_rows(self):
        assert compute_all_block_ranges([]) == []

    def test_no_blocks(self):
        rows = [MockRow("comment1"), MockRow("comment2")]
        assert compute_all_block_ranges(rows) == []

    def test_single_block(self):
        rows = [
            MockRow("<Motor>"),
            MockRow("data"),
            MockRow("</Motor>"),
        ]
        ranges = compute_all_block_ranges(rows)
        assert len(ranges) == 1
        assert ranges[0].start_idx == 0
        assert ranges[0].end_idx == 2
        assert ranges[0].name == "Motor"

    def test_self_closing_block(self):
        rows = [MockRow("<Spare />")]
        ranges = compute_all_block_ranges(rows)
        assert len(ranges) == 1
        assert ranges[0].start_idx == 0
        assert ranges[0].end_idx == 0

    def test_less_than_in_comment_text(self):
        """A "<" in the text before a tag does not split or rename the block."""
        rows = [
            MockRow("Level < 5 <Motor>"),
            MockRow("x"),
            MockRow("a < b </Motor>"),
            MockRow("q < 1 <Spare />"),
        ]
        ranges = compute_all_block_ranges(rows)
        assert [(r.name, r.start_idx, r.end_idx) for r in ranges] == [
            ("Motor", 0, 2),
            ("Spare", 3, 3),
        ]
        assert find_paired_tag_index(rows, 0) == 2
        assert find_paired_tag_index(rows, 2) == 0

    def test_multiple_blocks(self):
        rows = [
            MockRow("<A>"),
            MockRow("</A>"),
            MockRow("<B>"),
            MockRow("</B>"),
        ]
        ranges = compute_all_block_ranges(rows)
        assert len(ranges) == 2
        assert ranges[0].name == "A"
        assert ranges[1].name == "B"

    def test_nested_blocks(self):
        rows = [
            MockRow("<Outer>"),
            MockRow("<Inner>"),
            MockRow("</Inner>"),
            MockRow("</Outer>"),
        ]
        ranges = compute_all_block_ranges(rows)
        assert len(ranges) == 2
        assert ranges[0] == BlockRange(0, 3, "Outer", None, None)
        assert ranges[1] == BlockRange(1, 2, "Inner", None, None)

    def test_unclosed_tag_becomes_singular(self):
        rows = [MockRow("<Block>"), MockRow("no close")]
        ranges = compute_all_block_ranges(rows)
        assert len(ranges) == 1
        assert ranges[0].start_idx == 0
        assert ranges[0].end_idx == 0

    def test_bg_color_preserved(self):
        rows = [MockRow('<Motor bg="Red">'), MockRow("</Motor>")]
        ranges = compute_all_block_ranges(rows)
        assert ranges[0].bg_color == "Red"

    def test_memory_type_preserved(self):
        rows = [MockRow("<Block>", "T"), MockRow("</Block>", "T")]
        ranges = compute_all_block_ranges(rows)
        assert ranges[0].memory_type == "T"


class TestValidateBlockSpan:
    """Tests for validate_block_span()."""

    @dataclass
    class FakeAddressRow:
        memory_type: str

    def test_empty_rows(self):
        is_valid, error = validate_block_span([])
        assert is_valid is True
        assert error is None

    def test_single_type(self):
        rows = [self.FakeAddressRow("DS"), self.FakeAddressRow("DS")]
        is_valid, error = validate_block_span(rows)
        assert is_valid is True

    def test_paired_types_t_td(self):
        rows = [self.FakeAddressRow("T"), self.FakeAddressRow("TD")]
        is_valid, error = validate_block_span(rows)
        assert is_valid is True

    def test_paired_types_ct_ctd(self):
        rows = [self.FakeAddressRow("CT"), self.FakeAddressRow("CTD")]
        is_valid, error = validate_block_span(rows)
        assert is_valid is True

    def test_incompatible_types(self):
        rows = [self.FakeAddressRow("DS"), self.FakeAddressRow("DD")]
        is_valid, error = validate_block_span(rows)
        assert is_valid is False
        assert error is not None
        assert "DS" in error
        assert "DD" in error

    def test_three_types_invalid(self):
        rows = [
            self.FakeAddressRow("T"),
            self.FakeAddressRow("TD"),
            self.FakeAddressRow("DS"),
        ]
        is_valid, error = validate_block_span(rows)
        assert is_valid is False
