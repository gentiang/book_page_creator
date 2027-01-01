import secrets
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .layout import RenderedPage


@dataclass(frozen=True)
class UploadedImage:
    id: str
    filename: str
    path: Path
    media_type: str
    width: int
    height: int
    image_format: str


@dataclass(frozen=True)
class RenderedDocument:
    pages: list[RenderedPage]
    report: dict
    directory: Path


@dataclass
class Session:
    id: str
    temporary_directory: tempfile.TemporaryDirectory
    root: Path
    created_at: float
    last_accessed: float
    uploads: dict[str, UploadedImage] = field(default_factory=dict)
    document: RenderedDocument | None = None


class SessionStore:
    def __init__(self, ttl_seconds: int = 7200) -> None:
        self.ttl_seconds = ttl_seconds
        self.sessions: dict[str, Session] = {}
        self.lock = threading.RLock()

    def create(self) -> Session:
        with self.lock:
            self.cleanup_expired()
            session_id = secrets.token_urlsafe(18)
            temporary_directory = tempfile.TemporaryDirectory(prefix="book-page-studio-")
            now = time.time()
            session = Session(
                id=session_id,
                temporary_directory=temporary_directory,
                root=Path(temporary_directory.name),
                created_at=now,
                last_accessed=now,
            )
            (session.root / "originals").mkdir()
            self.sessions[session_id] = session
            return session

    def get(self, session_id: str) -> Session:
        with self.lock:
            self.cleanup_expired()
            session = self.sessions.get(session_id)
            if session is None:
                raise KeyError(session_id)
            session.last_accessed = time.time()
            return session

    def delete(self, session_id: str) -> None:
        with self.lock:
            session = self.sessions.pop(session_id, None)
            if session is not None:
                session.temporary_directory.cleanup()

    def cleanup_expired(self) -> None:
        now = time.time()
        expired = [
            session_id
            for session_id, session in self.sessions.items()
            if now - session.last_accessed > self.ttl_seconds
        ]
        for session_id in expired:
            session = self.sessions.pop(session_id)
            session.temporary_directory.cleanup()

    def close(self) -> None:
        with self.lock:
            sessions = list(self.sessions.values())
            self.sessions.clear()
            for session in sessions:
                session.temporary_directory.cleanup()

    def replace_document(self, session: Session, document: RenderedDocument) -> None:
        with self.lock:
            previous = session.document
            session.document = document
            if previous is not None:
                shutil.rmtree(previous.directory, ignore_errors=True)

    def new_upload_id(self) -> str:
        return uuid.uuid4().hex

    def new_render_directory(self, session: Session) -> Path:
        return session.root / f"rendered-{uuid.uuid4().hex}"
