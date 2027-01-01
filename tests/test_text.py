import pytest

from book_page_studio.text import (
    TextValidationError,
    extract_inclusive_range,
    normalize_passage,
)


def test_inclusive_range_preserves_punctuation_and_paragraphs():
    source = (
        'Ignore this. Start here, "quoted"!\nNext line.\n\n'
        "Last paragraph ends here. Ignore after."
    )
    passage = extract_inclusive_range(source, "Start here", "ends here.")
    result = normalize_passage(passage)
    assert result.ready
    assert result.text == (
        'Start here, "quoted"! Next line.\n\nLast paragraph ends here.'
    )


def test_ambiguous_boundaries_are_rejected():
    with pytest.raises(TextValidationError, match="start phrase"):
        extract_inclusive_range("Same words then Same words", "Same words", "then")
    with pytest.raises(TextValidationError, match="end phrase"):
        extract_inclusive_range("Start middle end", "Start", "missing")


def test_internal_quotes_and_punctuation_are_unchanged():
    result = normalize_passage(
        "He said, “Wait...”\nThen left—never returning!\n\nWas it \"right\"?"
    )
    assert result.text == (
        "He said, “Wait...” Then left—never returning!\n\nWas it \"right\"?"
    )


def test_line_end_hyphens_require_explicit_decisions():
    unresolved = normalize_passage("pro-\nvides")
    assert not unresolved.ready
    assert [candidate.id for candidate in unresolved.candidates] == ["p1-l1"]

    removed = normalize_passage("pro-\nvides", {"p1-l1": "remove"})
    kept = normalize_passage("short-\ncircuiting", {"p1-l1": "keep"})
    inline = normalize_passage("A short-circuiting thought.")
    assert removed.text == "provides"
    assert kept.text == "short-circuiting"
    assert inline.text == "A short-circuiting thought."


def test_blank_lines_preserve_paragraphs_while_single_wraps_are_joined():
    result = normalize_passage("First line\ncontinues here.\n\n\nSecond paragraph\nalso continues.")
    assert result.paragraphs == [
        "First line continues here.",
        "Second paragraph also continues.",
    ]
    assert result.text == "First line continues here.\n\nSecond paragraph also continues."


def test_stale_hyphen_decisions_are_rejected():
    with pytest.raises(TextValidationError, match="stale"):
        normalize_passage("No hyphen here.", {"p1-l1": "remove"})
