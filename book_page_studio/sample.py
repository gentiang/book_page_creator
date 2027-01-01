import argparse
import json
from pathlib import Path

from .render import render_book
from .text import normalize_passage

SAMPLE_TEXT = """The morning light rested on the quiet library steps. Mara opened the worn green book and found a short-circuiting thought waiting between its pages.

She read the first sentence twice, then smiled. “Some stories,” she whispered, “become doors.” Outside, the city continued without knowing that an afternoon had changed."""


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a verified sample PNG page set.")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    normalized = normalize_passage(SAMPLE_TEXT)
    if not normalized.ready or normalized.text is None:
        raise RuntimeError("The sample text did not normalize.")
    metadata = {
        "book_title": "The Green Library",
        "author": "A. N. Author",
        "year": "2025",
        "chapter": "Chapter One: The Open Door",
    }
    result = render_book(normalized.paragraphs, metadata, args.output, 240)
    print(
        json.dumps(
            {
                "verification": result.report,
                "pages": [str(page.path) for page in result.pages],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
