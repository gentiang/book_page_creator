import shutil
import subprocess
from contextlib import asynccontextmanager
from dataclasses import asdict
from io import BytesIO
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from .layout import DEFAULT_BOTTOM_MARGIN, LayoutError
from .render import render_book
from .storage import RenderedDocument, Session, SessionStore, UploadedImage
from .text import TextValidationError, extract_inclusive_range, normalize_passage
from .verification import VerificationError

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_TOTAL_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_UPLOADS = 10
MAX_IMAGE_PIXELS = 40_000_000
STATIC_DIRECTORY = Path(__file__).resolve().parent / "static"
IMAGE_TYPES = {
    "PNG": ("image/png", ".png"),
    "JPEG": ("image/jpeg", ".jpg"),
    "WEBP": ("image/webp", ".webp"),
}


class PrepareRequest(BaseModel):
    source_text: str = Field(min_length=1, max_length=2_000_000)
    start_phrase: str = Field(min_length=1, max_length=500)
    end_phrase: str = Field(min_length=1, max_length=500)
    hyphen_decisions: dict[str, str] = Field(default_factory=dict)


class RenderRequest(PrepareRequest):
    book_title: str = Field(min_length=1, max_length=300)
    author: str = Field(min_length=1, max_length=300)
    year: str = Field(min_length=1, max_length=100)
    chapter: str = Field(min_length=1, max_length=300)
    confirmed_text: str = Field(min_length=1, max_length=2_000_000)
    bottom_margin: int = Field(default=DEFAULT_BOTTOM_MARGIN, ge=120, le=600)
    confirm_metadata: bool = False
    confirm_boundaries: bool = False
    confirm_text: bool = False


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def get_session(request: Request, session_id: str) -> Session:
    try:
        return request.app.state.sessions.get(session_id)
    except KeyError as error:
        raise HTTPException(
            status_code=404, detail="This local session expired. Reload the page to start a new one."
        ) from error


def prepare_result(payload: PrepareRequest):
    try:
        passage = extract_inclusive_range(
            payload.source_text, payload.start_phrase, payload.end_phrase
        )
        result = normalize_passage(passage, payload.hyphen_decisions)
    except TextValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return result


def cleaned_metadata(payload: RenderRequest) -> dict[str, str]:
    metadata = {
        "book_title": payload.book_title.strip(),
        "author": payload.author.strip(),
        "year": payload.year.strip(),
        "chapter": payload.chapter.strip(),
    }
    if any(not value for value in metadata.values()):
        raise HTTPException(status_code=422, detail="All metadata fields are required.")
    return metadata


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        app.state.sessions.close()

    app = FastAPI(title="Book Page Studio", lifespan=lifespan)
    app.state.sessions = SessionStore()
    app.mount("/static", StaticFiles(directory=STATIC_DIRECTORY), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIRECTORY / "index.html")

    @app.get("/api/config")
    def config() -> dict:
        return {
            "ocr_available": ocr_available(),
            "max_upload_bytes": MAX_UPLOAD_BYTES,
            "max_total_upload_bytes": MAX_TOTAL_UPLOAD_BYTES,
            "max_uploads": MAX_UPLOADS,
            "default_bottom_margin": DEFAULT_BOTTOM_MARGIN,
            "page_width": 1654,
            "page_height": 2339,
            "body_font_size": 52,
            "line_spacing": 76,
        }

    @app.post("/api/sessions", status_code=201)
    def create_session() -> dict:
        session = app.state.sessions.create()
        return {"session_id": session.id, "ocr_available": ocr_available()}

    @app.delete("/api/sessions/{session_id}", status_code=204)
    def delete_session(request: Request, session_id: str) -> None:
        get_session(request, session_id)
        request.app.state.sessions.delete(session_id)

    @app.post("/api/sessions/{session_id}/uploads", status_code=201)
    async def upload_images(
        request: Request, session_id: str, files: list[UploadFile] = File(...)
    ) -> dict:
        session = get_session(request, session_id)
        if not files:
            raise HTTPException(status_code=422, detail="Choose at least one screenshot.")
        if len(session.uploads) + len(files) > MAX_UPLOADS:
            raise HTTPException(status_code=413, detail=f"A session allows at most {MAX_UPLOADS} images.")

        validated: list[tuple[UploadFile, bytes, str, str, str, int, int]] = []
        total_bytes = 0
        for upload in files:
            data = await upload.read(MAX_UPLOAD_BYTES + 1)
            await upload.close()
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Each image must be 20 MB or smaller.")
            total_bytes += len(data)
            if total_bytes > MAX_TOTAL_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Combined uploads must be 100 MB or smaller.")
            try:
                with Image.open(BytesIO(data)) as image:
                    image_format = image.format
                    width, height = image.size
                    if image_format not in IMAGE_TYPES:
                        raise HTTPException(
                            status_code=415, detail="Only PNG, JPEG, and WebP images are accepted."
                        )
                    if width * height > MAX_IMAGE_PIXELS:
                        raise HTTPException(status_code=413, detail="The image has too many pixels.")
                    image.verify()
            except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as error:
                raise HTTPException(status_code=415, detail="The upload is not a readable image.") from error
            media_type, suffix = IMAGE_TYPES[image_format]
            validated.append((upload, data, image_format, media_type, suffix, width, height))

        stored: list[UploadedImage] = []
        for upload, data, image_format, media_type, suffix, width, height in validated:
            upload_id = app.state.sessions.new_upload_id()
            path = session.root / "originals" / f"{upload_id}{suffix}"
            path.write_bytes(data)
            image = UploadedImage(
                id=upload_id,
                filename=Path(upload.filename or "screenshot").name[:255],
                path=path,
                media_type=media_type,
                width=width,
                height=height,
                image_format=image_format,
            )
            session.uploads[upload_id] = image
            stored.append(image)

        return {
            "uploads": [upload_response(session.id, image) for image in stored],
            "ocr_available": ocr_available(),
        }

    @app.get("/api/sessions/{session_id}/uploads/{upload_id}/content")
    def original_image(request: Request, session_id: str, upload_id: str) -> FileResponse:
        session = get_session(request, session_id)
        image = session.uploads.get(upload_id)
        if image is None:
            raise HTTPException(status_code=404, detail="Upload not found.")
        response = FileResponse(image.path, media_type=image.media_type)
        response.headers["Content-Disposition"] = "inline"
        return response

    @app.post("/api/sessions/{session_id}/uploads/{upload_id}/ocr")
    def ocr_image(request: Request, session_id: str, upload_id: str) -> dict:
        session = get_session(request, session_id)
        image = session.uploads.get(upload_id)
        if image is None:
            raise HTTPException(status_code=404, detail="Upload not found.")
        executable = shutil.which("tesseract")
        if executable is None:
            raise HTTPException(
                status_code=503,
                detail="OCR is unavailable. Type or paste the transcription manually; no text has been guessed.",
            )
        try:
            completed = subprocess.run(
                [executable, str(image.path), "stdout"],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise HTTPException(
                status_code=422, detail="OCR failed. Transcribe this image manually."
            ) from error
        if completed.returncode != 0 or not completed.stdout.strip():
            raise HTTPException(
                status_code=422, detail="OCR returned no usable draft. Transcribe this image manually."
            )
        return {"draft_text": completed.stdout, "is_draft": True, "upload_id": upload_id}

    @app.post("/api/sessions/{session_id}/prepare")
    def prepare(request: Request, session_id: str, payload: PrepareRequest) -> dict:
        get_session(request, session_id)
        result = prepare_result(payload)
        return {
            "ready": result.ready,
            "confirmed_text": result.text,
            "paragraph_count": len(result.paragraphs),
            "hyphen_candidates": [asdict(candidate) for candidate in result.candidates],
            "message": (
                "Passage prepared. Review the exact normalized text below."
                if result.ready
                else "Review every line-end hyphen, then prepare the passage again."
            ),
        }

    @app.post("/api/sessions/{session_id}/render", status_code=201)
    def render(request: Request, session_id: str, payload: RenderRequest) -> dict:
        session = get_session(request, session_id)
        if not (payload.confirm_metadata and payload.confirm_boundaries and payload.confirm_text):
            raise HTTPException(
                status_code=422,
                detail="Explicit confirmation of metadata, boundaries, and final text is required.",
            )
        result = prepare_result(payload)
        if not result.ready or result.text is None:
            raise HTTPException(
                status_code=422, detail="Complete the line-end hyphen review before rendering."
            )
        if result.text != payload.confirmed_text:
            raise HTTPException(
                status_code=422,
                detail="The confirmed text is stale or differs from the prepared passage. Review it again.",
            )
        metadata = cleaned_metadata(payload)
        output_directory = app.state.sessions.new_render_directory(session)
        try:
            rendered = render_book(
                result.paragraphs, metadata, output_directory, payload.bottom_margin
            )
        except (LayoutError, TextValidationError) as error:
            shutil.rmtree(output_directory, ignore_errors=True)
            raise HTTPException(status_code=422, detail=str(error)) from error
        except VerificationError as error:
            shutil.rmtree(output_directory, ignore_errors=True)
            raise HTTPException(
                status_code=500, detail=f"PNG verification failed: {error}"
            ) from error

        document = RenderedDocument(rendered.pages, rendered.report, output_directory)
        app.state.sessions.replace_document(session, document)
        return {
            "page_count": len(rendered.pages),
            "pages": [page_response(session.id, page.layout.number) for page in rendered.pages],
            "verification": rendered.report,
        }

    @app.get("/api/sessions/{session_id}/pages/{page_number}")
    def download_page(
        request: Request, session_id: str, page_number: int, inline: bool = False
    ) -> FileResponse:
        session = get_session(request, session_id)
        document = session.document
        if document is None or not 1 <= page_number <= len(document.pages):
            raise HTTPException(status_code=404, detail="Rendered page not found. Render the passage first.")
        rendered = document.pages[page_number - 1]
        filename = f"book-page-studio-page-{page_number:02d}.png"
        response = FileResponse(rendered.path, media_type="image/png", filename=filename)
        if inline:
            response.headers["Content-Disposition"] = f'inline; filename="{filename}"'
        return response

    return app


def upload_response(session_id: str, image: UploadedImage) -> dict:
    return {
        "id": image.id,
        "filename": image.filename,
        "width": image.width,
        "height": image.height,
        "format": image.image_format,
        "content_url": f"/api/sessions/{session_id}/uploads/{image.id}/content",
        "ocr_url": f"/api/sessions/{session_id}/uploads/{image.id}/ocr",
    }


def page_response(session_id: str, page_number: int) -> dict:
    base = f"/api/sessions/{session_id}/pages/{page_number}"
    return {
        "number": page_number,
        "download_url": base,
        "preview_url": f"{base}?inline=1",
        "filename": f"book-page-studio-page-{page_number:02d}.png",
    }


app = create_app()
