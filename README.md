# Book Page Studio

Book Page Studio is a local FastAPI and Pillow web app that turns typed text or book-reader screenshots into flat, front-facing A4 portrait PNG pages. It uses one responsive HTML/CSS/JavaScript frontend, bundled DejaVu Serif fonts, temporary local storage, and no generative image model or cloud service.

## Local setup and run

Python 3.11 or newer is recommended.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn book_page_studio.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in a browser. The server binds to loopback only with this command. Do not expose it to a public network.

On Windows, activate the virtual environment with `.venv\Scripts\activate` before installing and running.

## Workflow

1. Select one or more PNG, JPEG, or WebP screenshots in reading order, or paste/type text directly. Each image may be 20 MB; a session accepts up to 10 images and 100 MB combined.
2. If local Tesseract OCR is installed, request an OCR draft for an image. The draft is appended to the editable transcription only after you request it. If OCR is unavailable or fails, use manual transcription; the app never guesses unclear words or metadata.
3. Enter the book title, author, year of writing, and chapter. Enter exact, case-sensitive inclusive start and end phrases. Each phrase must occur exactly once so ambiguous boundaries are rejected.
4. Select **Review passage**. Use blank lines between paragraphs. Single newlines are treated as printed line wraps and joined. Every hyphen at a printed line ending requires an explicit **remove** or **keep** decision, which protects genuine hyphenated compounds from silent dehyphenation.
5. Review the normalized final passage and browser layout approximation. Check all three confirmation boxes: metadata, boundaries/reading order, and final text.
6. Select **Verify and render PNG pages**. The server renders, reopens, and verifies every page, then displays actual PNG previews and normal browser download links. Each download endpoint returns `image/png` with an attachment filename. This version has no PDF or ZIP output.

Changing source text, boundaries, metadata, margins, or hyphen decisions invalidates the relevant confirmation and clears stale results.

## Rendering and verification

- 1654 × 2339 px A4 portrait, RGB PNG, 200 DPI metadata, white background.
- 180 px side margins, 140 px top margin, and configurable 120–600 px bottom whitespace (default 240 px).
- Bundled DejaVu Serif body text at exactly 52 px with exactly 76 px line-slot spacing. The font never shrinks to fit content.
- First-page-only header: italic title, author, year, then bold chapter. No running titles, page numbers, continuation labels, interface text, or extra printed metadata.
- Programmatic wrapping and pagination prefer paragraph boundaries. Long paragraphs continue at a sentence boundary when possible, otherwise at a line boundary.
- One typographic opening quote is placed directly before the first word; one closing quote follows the final source character. Existing internal quotation marks are preserved and quotes are not repeated at page breaks.
- Every PNG is reopened with Pillow, checked for PNG format, dimensions, DPI, and successful decoding. Text is reconstructed from the actual wrapped layout lines used to draw those PNGs and compared exactly with the confirmed normalized paragraphs. Quote placement, paragraph breaks, line spacing, and text bounding boxes are also checked.

A single word wider than the writable area is rejected with an explanation rather than clipped, shrunk, or split. Very long metadata is likewise rejected if it leaves no writable body area.

## Tests and sample

```bash
python -m pip install -r requirements-dev.txt
pytest -q
python -m book_page_studio.sample --output /tmp/book-page-studio-sample
```

The sample command prints its verification report and the generated PNG paths. Tests cover punctuation and internal quotes, genuine and printed hyphens, paragraph preservation, inclusive boundaries, long-passage pagination, clipping prevention, confirmations, upload validation, and actual PNG HTTP responses.

## Storage and limitations

- Sessions are in memory. Originals and rendered files live in a temporary directory, are never edited in place, and are deleted after two hours of inactivity, on session deletion, or on server shutdown. Restarting the server invalidates browser sessions.
- OCR is optional and depends on a local `tesseract` executable. No OCR text or metadata is automatically confirmed.
- The browser preview before rendering is an approximation, not the final pagination. The reopened PNGs and server verification report are authoritative.
- Exact-text verification compares the confirmed source with the layout lines used for drawing; it does not claim to re-OCR the rendered pixels.
- This version returns PNG pages only.

## Font license

DejaVu Serif regular, italic, and bold are bundled under `book_page_studio/assets/fonts/`. Their license is included at `book_page_studio/assets/fonts/LICENSE-DejaVu.txt`. Font files are loaded relative to the application package, not from sandbox-specific absolute paths.
