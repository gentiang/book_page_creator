from dataclasses import replace

import pytest
from PIL import Image

from book_page_studio.layout import (
    LINE_SPACING,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    LayoutEngine,
    LayoutError,
    wrap_text,
)
from book_page_studio.render import render_book
from book_page_studio.text import normalize_passage
from book_page_studio.verification import VerificationError, verify_rendered_pages


def test_png_render_reopens_and_verifies_quotes_and_punctuation(tmp_path, metadata):
    normalized = normalize_passage(
        "Mara opened the book. “Some stories,” she whispered, “become doors.”\n"
        "A short-circuiting thought waited; was it real?\n\n"
        "The final sentence stays exact!"
    )
    result = render_book(normalized.paragraphs, metadata, tmp_path, 240)

    assert result.report["verified"]
    assert result.report["text_match"]
    assert result.report["quote_placement_verified"]
    assert result.report["paragraph_breaks_preserved"]
    assert len(result.pages) == 1
    with Image.open(result.pages[0].path) as image:
        assert image.format == "PNG"
        assert image.size == (PAGE_WIDTH, PAGE_HEIGHT)
        assert image.info["dpi"] == pytest.approx((200, 200), abs=0.1)
        image.load()

    text_lines = [
        line for line in result.pages[0].layout.body_lines if line.kind == "text"
    ]
    assert text_lines[0].text.startswith("“Mara")
    assert text_lines[-1].text.endswith("exact!”")
    assert any(line.kind == "paragraph_break" for line in result.pages[0].layout.body_lines)


def test_long_passage_paginates_without_loss_or_duplication(tmp_path, metadata):
    paragraphs = [
        (
            f"Paragraph {index} begins with a complete sentence. "
            + " ".join(f"word{index}_{word}" for word in range(34))
            + " It ends with punctuation."
        )
        for index in range(1, 19)
    ]
    result = render_book(paragraphs, metadata, tmp_path, 240)

    assert len(result.pages) > 1
    assert result.report["page_count"] == len(result.pages)
    assert result.report["text_match"]
    for page in result.pages:
        assert page.layout.body_lines[0].kind == "text"
        assert page.layout.body_lines[-1].kind == "text"
        with Image.open(page.path) as image:
            assert image.size == (PAGE_WIDTH, PAGE_HEIGHT)
            image.verify()


def test_page_break_prefers_moving_a_whole_paragraph(metadata):
    engine = LayoutEngine(240)
    _, body_top = engine.build_header(metadata)
    first_capacity = engine.remaining_slots(body_top)

    def paragraph_with_lines(target, prefix="", suffix=""):
        words = ["word0"]
        while True:
            text = " ".join(words)
            count = len(
                wrap_text(prefix + text + suffix, engine.fonts.get("body"), engine.content_width)
            )
            if count == target:
                return text
            assert count < target
            words.append(f"word{len(words)}")

    first = paragraph_with_lines(first_capacity - 1, prefix="“")
    second = paragraph_with_lines(2, suffix="”")
    result = engine.layout([first, second], metadata)

    assert len(result.pages) == 2
    assert {line.paragraph_index for line in result.pages[0].body_lines} == {0}
    assert {line.paragraph_index for line in result.pages[1].body_lines} == {1}


def test_one_long_paragraph_continues_without_continuation_labels(tmp_path, metadata):
    paragraph = " ".join(
        f"Sentence {index} preserves every word and ends cleanly." for index in range(90)
    )
    result = render_book([paragraph], metadata, tmp_path, 240)

    assert len(result.pages) > 1
    assert result.report["text_match"]
    all_text = " ".join(
        line.text
        for page in result.pages
        for line in page.layout.body_lines
        if line.kind == "text"
    )
    assert "continuation" not in all_text.lower()
    assert all_text.startswith("“Sentence 0")
    assert all_text.endswith("cleanly.”")


def test_clipping_prevention_rejects_an_unbreakable_word(tmp_path, metadata):
    with pytest.raises(LayoutError, match="too wide"):
        render_book(["x" * 500], metadata, tmp_path, 240)
    assert list(tmp_path.glob("*.png")) == []


def test_bottom_whitespace_and_line_spacing_are_verified(tmp_path, metadata):
    result = render_book(["A short confirmed passage."], metadata, tmp_path, 400)
    assert result.report["bottom_margin_px"] == 400
    for page in result.pages:
        lines = page.layout.body_lines
        for first, second in zip(lines, lines[1:]):
            assert second.y - first.y == LINE_SPACING
        assert lines[-1].y + LINE_SPACING <= PAGE_HEIGHT - 400


def test_verification_detects_changed_wrapped_text(tmp_path, metadata):
    result = render_book(["Exact text stays unchanged."], metadata, tmp_path, 240)
    page = result.pages[0]
    first_line = next(line for line in page.layout.body_lines if line.kind == "text")
    page.layout.body_lines[page.layout.body_lines.index(first_line)] = replace(
        first_line, text=first_line.text.replace("Exact", "Changed")
    )
    with pytest.raises(VerificationError, match="differs"):
        verify_rendered_pages(result.pages, ["Exact text stays unchanged."], 240)
