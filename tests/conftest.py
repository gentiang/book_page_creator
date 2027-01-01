import pytest
from fastapi.testclient import TestClient

from book_page_studio.app import create_app


@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def metadata():
    return {
        "book_title": "A Book of Exact Words",
        "author": "Ada Writer",
        "year": "2025",
        "chapter": "Chapter 1: Begin",
    }
