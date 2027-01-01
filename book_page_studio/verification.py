from PIL import Image, ImageDraw

from .layout import (
    BODY_FONT_SIZE,
    CLOSING_QUOTE,
    LEFT_MARGIN,
    LINE_SPACING,
    OPENING_QUOTE,
    PAGE_DPI,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    RIGHT_MARGIN,
    TOP_MARGIN,
    FontBook,
    RenderedPage,
)


class VerificationError(RuntimeError):
    pass


def verify_rendered_pages(
    pages: list[RenderedPage], source_paragraphs: list[str], bottom_margin: int
) -> dict:
    if not pages:
        raise VerificationError("No pages were generated.")
    fonts = FontBook()
    paragraph_lines: dict[int, list[str]] = {}

    for expected_number, rendered in enumerate(pages, start=1):
        layout = rendered.layout
        if layout.number != expected_number:
            raise VerificationError("Pages are out of reading order.")
        with Image.open(rendered.path) as image:
            if image.format != "PNG":
                raise VerificationError(f"Page {expected_number} is not a PNG.")
            if image.size != (PAGE_WIDTH, PAGE_HEIGHT):
                raise VerificationError(f"Page {expected_number} has incorrect dimensions.")
            dpi = image.info.get("dpi", (0, 0))
            if abs(dpi[0] - PAGE_DPI) > 0.1 or abs(dpi[1] - PAGE_DPI) > 0.1:
                raise VerificationError(f"Page {expected_number} does not have 200 DPI metadata.")
            image.verify()

        with Image.open(rendered.path) as image:
            image.load()
            if image.convert("L").getextrema() == (255, 255):
                raise VerificationError(f"Page {expected_number} is blank.")
            draw = ImageDraw.Draw(image)
            previous_y: int | None = None
            for line in layout.body_lines:
                if previous_y is not None and line.y - previous_y != LINE_SPACING:
                    raise VerificationError(f"Page {expected_number} has inconsistent line spacing.")
                previous_y = line.y
                if line.y + LINE_SPACING > PAGE_HEIGHT - bottom_margin:
                    raise VerificationError(f"Page {expected_number} exceeds the bottom whitespace.")
                if line.kind == "paragraph_break":
                    if line.text:
                        raise VerificationError("A paragraph-break line contains unexpected text.")
                    continue
                if line.kind != "text":
                    raise VerificationError("Unknown body line type.")
                bounding_box = draw.textbbox(
                    (line.x, line.y), line.text, font=fonts.get("body")
                )
                assert_box_within_margins(bounding_box, expected_number, bottom_margin)
                if bounding_box[1] < line.y or bounding_box[3] > line.y + LINE_SPACING:
                    raise VerificationError(
                        f"Page {expected_number} has text outside its 76 px line slot."
                    )
                paragraph_lines.setdefault(line.paragraph_index, []).append(line.text)

            text_lines = [line for line in layout.body_lines if line.kind == "text"]
            for first, second in zip(text_lines, text_lines[1:]):
                first_position = layout.body_lines.index(first)
                second_position = layout.body_lines.index(second)
                between = layout.body_lines[first_position + 1 : second_position]
                has_break = any(line.kind == "paragraph_break" for line in between)
                if first.paragraph_index != second.paragraph_index and not has_break:
                    raise VerificationError(f"Page {expected_number} lost a paragraph break.")
                if first.paragraph_index == second.paragraph_index and has_break:
                    raise VerificationError(f"Page {expected_number} added a paragraph break.")

            for line in layout.header_lines:
                bounding_box = draw.textbbox(
                    (line.x, line.y), line.text, font=fonts.get(line.role)
                )
                assert_box_within_margins(bounding_box, expected_number, bottom_margin)

    expected_indices = list(range(len(source_paragraphs)))
    if sorted(paragraph_lines) != expected_indices:
        raise VerificationError("Paragraph numbering was omitted or duplicated.")
    display_paragraphs = [
        " ".join(paragraph_lines[index]) for index in expected_indices
    ]
    if not display_paragraphs[0].startswith(OPENING_QUOTE):
        raise VerificationError("The opening typographic quote is missing.")
    if len(display_paragraphs[0]) < 2 or display_paragraphs[0][1].isspace():
        raise VerificationError("The opening quote is not directly before the first word.")
    if not display_paragraphs[-1].endswith(CLOSING_QUOTE):
        raise VerificationError("The closing typographic quote is missing.")

    reconstructed = list(display_paragraphs)
    reconstructed[0] = reconstructed[0][len(OPENING_QUOTE) :]
    reconstructed[-1] = reconstructed[-1][: -len(CLOSING_QUOTE)]
    if reconstructed != source_paragraphs:
        raise VerificationError("Reconstructed text differs from the confirmed source.")
    if "\n\n".join(reconstructed) != "\n\n".join(source_paragraphs):
        raise VerificationError("Reconstructed paragraph breaks differ from the confirmed source.")

    return {
        "verified": True,
        "page_count": len(pages),
        "format": "PNG",
        "dimensions": [PAGE_WIDTH, PAGE_HEIGHT],
        "dpi": PAGE_DPI,
        "body_font_size_px": BODY_FONT_SIZE,
        "line_spacing_px": LINE_SPACING,
        "bottom_margin_px": bottom_margin,
        "text_match": True,
        "paragraph_breaks_preserved": True,
        "quote_placement_verified": True,
        "bounding_boxes_within_margins": True,
        "png_reopened_and_decoded": True,
    }


def assert_box_within_margins(
    bounding_box: tuple[int, int, int, int], page_number: int, bottom_margin: int
) -> None:
    left, top, right, bottom = bounding_box
    if left < LEFT_MARGIN or right > PAGE_WIDTH - RIGHT_MARGIN:
        raise VerificationError(f"Page {page_number} has text outside the side margins.")
    if top < TOP_MARGIN or bottom > PAGE_HEIGHT - bottom_margin:
        raise VerificationError(f"Page {page_number} has clipped text or insufficient page margins.")
