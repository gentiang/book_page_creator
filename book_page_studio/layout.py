import re
from dataclasses import dataclass, field
from pathlib import Path

from PIL import ImageFont

PAGE_WIDTH = 1654
PAGE_HEIGHT = 2339
PAGE_DPI = 200
LEFT_MARGIN = 180
RIGHT_MARGIN = 180
TOP_MARGIN = 140
DEFAULT_BOTTOM_MARGIN = 240
BODY_FONT_SIZE = 52
LINE_SPACING = 76
OPENING_QUOTE = "\u201c"
CLOSING_QUOTE = "\u201d"
FONT_DIRECTORY = Path(__file__).resolve().parent / "assets" / "fonts"


class LayoutError(ValueError):
    pass


class FontBook:
    def __init__(self) -> None:
        self.fonts = {
            "body": ImageFont.truetype(str(FONT_DIRECTORY / "DejaVuSerif.ttf"), BODY_FONT_SIZE),
            "title": ImageFont.truetype(str(FONT_DIRECTORY / "DejaVuSerif-Italic.ttf"), 60),
            "author": ImageFont.truetype(str(FONT_DIRECTORY / "DejaVuSerif.ttf"), 46),
            "year": ImageFont.truetype(str(FONT_DIRECTORY / "DejaVuSerif.ttf"), 40),
            "chapter": ImageFont.truetype(str(FONT_DIRECTORY / "DejaVuSerif-Bold.ttf"), 52),
        }

    def get(self, role: str) -> ImageFont.FreeTypeFont:
        return self.fonts[role]


@dataclass(frozen=True)
class HeaderLine:
    text: str
    role: str
    x: int
    y: int


@dataclass(frozen=True)
class BodyLine:
    text: str
    paragraph_index: int
    y: int
    x: int
    kind: str = "text"


@dataclass
class PageLayout:
    number: int
    body_top: int
    header_lines: list[HeaderLine] = field(default_factory=list)
    body_lines: list[BodyLine] = field(default_factory=list)


@dataclass(frozen=True)
class LayoutResult:
    pages: list[PageLayout]
    source_paragraphs: list[str]
    bottom_margin: int


@dataclass(frozen=True)
class RenderedPage:
    path: Path
    layout: PageLayout


@dataclass(frozen=True)
class RenderResult:
    pages: list[RenderedPage]
    report: dict


def ink_width(text: str, font: ImageFont.FreeTypeFont) -> int:
    left, _, right, _ = font.getbbox(text)
    return right - left


def draw_x(text: str, font: ImageFont.FreeTypeFont) -> int:
    return LEFT_MARGIN - font.getbbox(text)[0]


def wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split(" ")
    if not words or not words[0]:
        raise LayoutError("Cannot wrap an empty text line.")
    lines: list[str] = []
    current = words[0]
    if ink_width(current, font) > max_width:
        raise LayoutError("A single word is too wide for the page margins. Edit the text; it will not be clipped or shrunk.")
    for word in words[1:]:
        candidate = f"{current} {word}"
        if ink_width(candidate, font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
        if ink_width(current, font) > max_width:
            raise LayoutError("A single word is too wide for the page margins. Edit the text; it will not be clipped or shrunk.")
    lines.append(current)
    return lines


def is_sentence_end(line: str) -> bool:
    return bool(re.search(r"[.!?][\"'’”)\]]*$", line))


class LayoutEngine:
    def __init__(self, bottom_margin: int = DEFAULT_BOTTOM_MARGIN) -> None:
        if not 120 <= bottom_margin <= 600:
            raise LayoutError("Bottom whitespace must be between 120 and 600 pixels.")
        self.bottom_margin = bottom_margin
        self.fonts = FontBook()
        self.content_width = PAGE_WIDTH - LEFT_MARGIN - RIGHT_MARGIN

    def build_header(self, metadata: dict[str, str]) -> tuple[list[HeaderLine], int]:
        specifications = [
            ("title", metadata["book_title"], 68),
            ("author", metadata["author"], 60),
            ("year", metadata["year"], 54),
            ("chapter", metadata["chapter"], 68),
        ]
        lines: list[HeaderLine] = []
        y = TOP_MARGIN
        for role, value, leading in specifications:
            font = self.fonts.get(role)
            for wrapped in wrap_text(value, font, self.content_width):
                lines.append(HeaderLine(wrapped, role, draw_x(wrapped, font), y))
                y += leading
        body_top = y + 64
        if body_top + LINE_SPACING > PAGE_HEIGHT - self.bottom_margin:
            raise LayoutError("The header is too long for the page. Shorten the metadata.")
        return lines, body_top

    def remaining_slots(self, y: int) -> int:
        return max(0, (PAGE_HEIGHT - self.bottom_margin - y) // LINE_SPACING)

    def choose_split(self, lines: list[str], capacity: int) -> int:
        sentence_boundaries = [
            index for index in range(1, capacity + 1) if is_sentence_end(lines[index - 1])
        ]
        return sentence_boundaries[-1] if sentence_boundaries else capacity

    def layout(self, source_paragraphs: list[str], metadata: dict[str, str]) -> LayoutResult:
        if not source_paragraphs:
            raise LayoutError("The confirmed passage is empty.")
        display_paragraphs = list(source_paragraphs)
        display_paragraphs[0] = OPENING_QUOTE + display_paragraphs[0]
        display_paragraphs[-1] = display_paragraphs[-1] + CLOSING_QUOTE

        header, first_body_top = self.build_header(metadata)
        current = PageLayout(1, first_body_top, header)
        pages: list[PageLayout] = []
        y = first_body_top

        def start_next_page() -> None:
            nonlocal current, y
            pages.append(current)
            current = PageLayout(len(pages) + 1, TOP_MARGIN)
            y = TOP_MARGIN

        def append_line(text: str, paragraph_index: int, kind: str = "text") -> None:
            nonlocal y
            x = draw_x(text, self.fonts.get("body")) if text else LEFT_MARGIN
            current.body_lines.append(BodyLine(text, paragraph_index, y, x, kind))
            y += LINE_SPACING

        for paragraph_index, paragraph in enumerate(display_paragraphs):
            remaining_lines = wrap_text(paragraph, self.fonts.get("body"), self.content_width)
            while remaining_lines:
                same_paragraph = bool(current.body_lines) and (
                    current.body_lines[-1].paragraph_index == paragraph_index
                )
                needs_spacer = bool(current.body_lines) and not same_paragraph
                required = len(remaining_lines) + int(needs_spacer)
                available = self.remaining_slots(y)

                if required <= available:
                    if needs_spacer:
                        append_line("", paragraph_index, "paragraph_break")
                    for line in remaining_lines:
                        append_line(line, paragraph_index)
                    remaining_lines = []
                    continue

                if current.body_lines and not same_paragraph:
                    start_next_page()
                    continue

                if available == 0:
                    if current.body_lines:
                        start_next_page()
                        continue
                    raise LayoutError("The page has no writable body area. Check the metadata and margins.")

                split_at = self.choose_split(remaining_lines, available)
                for line in remaining_lines[:split_at]:
                    append_line(line, paragraph_index)
                remaining_lines = remaining_lines[split_at:]
                start_next_page()

        pages.append(current)
        return LayoutResult(pages, list(source_paragraphs), self.bottom_margin)
