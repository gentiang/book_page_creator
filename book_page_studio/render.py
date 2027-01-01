from pathlib import Path

from PIL import Image, ImageDraw

from .layout import (
    PAGE_DPI,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    FontBook,
    LayoutEngine,
    LayoutResult,
    RenderedPage,
    RenderResult,
)
from .verification import verify_rendered_pages


def draw_layout(layout: LayoutResult, output_directory: Path) -> list[RenderedPage]:
    output_directory.mkdir(parents=True, exist_ok=True)
    fonts = FontBook()
    rendered_pages: list[RenderedPage] = []
    for page in layout.pages:
        image = Image.new("RGB", (PAGE_WIDTH, PAGE_HEIGHT), "white")
        draw = ImageDraw.Draw(image)
        for line in page.header_lines:
            draw.text(
                (line.x, line.y), line.text, font=fonts.get(line.role), fill="black"
            )
        for line in page.body_lines:
            if line.kind == "text":
                draw.text(
                    (line.x, line.y),
                    line.text,
                    font=fonts.get("body"),
                    fill="black",
                )
        path = output_directory / f"page-{page.number:02d}.png"
        image.save(path, format="PNG", dpi=(PAGE_DPI, PAGE_DPI))
        rendered_pages.append(RenderedPage(path, page))
    return rendered_pages


def render_book(
    source_paragraphs: list[str], metadata: dict[str, str], output_directory: Path, bottom_margin: int
) -> RenderResult:
    layout = LayoutEngine(bottom_margin).layout(source_paragraphs, metadata)
    pages = draw_layout(layout, output_directory)
    report = verify_rendered_pages(pages, source_paragraphs, bottom_margin)
    return RenderResult(pages, report)
