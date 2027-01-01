from io import BytesIO

from PIL import Image


def create_session(client):
    response = client.post("/api/sessions")
    assert response.status_code == 201
    return response.json()["session_id"]


def prepare(client, session_id, source, start, end, decisions=None):
    return client.post(
        f"/api/sessions/{session_id}/prepare",
        json={
            "source_text": source,
            "start_phrase": start,
            "end_phrase": end,
            "hyphen_decisions": decisions or {},
        },
    )


def render_payload(prepared, metadata):
    return {
        "source_text": prepared["source_text"],
        "start_phrase": prepared["start_phrase"],
        "end_phrase": prepared["end_phrase"],
        "hyphen_decisions": prepared.get("hyphen_decisions", {}),
        "book_title": metadata["book_title"],
        "author": metadata["author"],
        "year": metadata["year"],
        "chapter": metadata["chapter"],
        "confirmed_text": prepared["confirmed_text"],
        "bottom_margin": 240,
        "confirm_metadata": False,
        "confirm_boundaries": False,
        "confirm_text": False,
    }


def test_confirmations_and_actual_png_download(client, metadata):
    session_id = create_session(client)
    source = (
        'Prefix. "Hello," she said.\nThis is short-circuiting.\n\n'
        "Final paragraph ends here. Suffix."
    )
    response = prepare(client, session_id, source, '"Hello,"', "ends here.")
    assert response.status_code == 200
    prepared = response.json()
    assert prepared["ready"]
    assert prepared["confirmed_text"] == (
        '"Hello," she said. This is short-circuiting.\n\nFinal paragraph ends here.'
    )
    request_data = {
        "source_text": source,
        "start_phrase": '"Hello,"',
        "end_phrase": "ends here.",
        "confirmed_text": prepared["confirmed_text"],
    }
    payload = render_payload(request_data, metadata)

    locked = client.post(f"/api/sessions/{session_id}/render", json=payload)
    assert locked.status_code == 422
    assert "confirmation" in locked.json()["detail"]

    payload.update(
        confirm_metadata=True, confirm_boundaries=True, confirm_text=True
    )
    rendered = client.post(f"/api/sessions/{session_id}/render", json=payload)
    assert rendered.status_code == 201, rendered.text
    document = rendered.json()
    assert document["page_count"] == 1
    assert document["verification"]["text_match"]
    assert document["verification"]["png_reopened_and_decoded"]

    page = document["pages"][0]
    download = client.get(page["download_url"])
    assert download.status_code == 200
    assert download.headers["content-type"] == "image/png"
    assert "attachment" in download.headers["content-disposition"]
    assert page["filename"] in download.headers["content-disposition"]
    assert download.content.startswith(b"\x89PNG\r\n\x1a\n")
    with Image.open(BytesIO(download.content)) as image:
        assert image.format == "PNG"
        assert image.size == (1654, 2339)
        image.verify()

    preview = client.get(page["preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/png"
    assert "inline" in preview.headers["content-disposition"]

    payload["confirmed_text"] += " stale"
    stale = client.post(f"/api/sessions/{session_id}/render", json=payload)
    assert stale.status_code == 422
    assert "stale" in stale.json()["detail"]


def test_hyphen_review_is_enforced_by_http_api(client, metadata):
    session_id = create_session(client)
    source = "pro-\nvides"
    unresolved = prepare(client, session_id, source, "pro-", "vides")
    assert unresolved.status_code == 200
    assert not unresolved.json()["ready"]
    assert unresolved.json()["hyphen_candidates"][0]["id"] == "p1-l1"

    resolved = prepare(
        client, session_id, source, "pro-", "vides", {"p1-l1": "remove"}
    )
    assert resolved.json()["ready"]
    assert resolved.json()["confirmed_text"] == "provides"
    request_data = {
        "source_text": source,
        "start_phrase": "pro-",
        "end_phrase": "vides",
        "hyphen_decisions": {"p1-l1": "remove"},
        "confirmed_text": resolved.json()["confirmed_text"],
    }
    payload = render_payload(request_data, metadata)
    payload.update(
        confirm_metadata=True, confirm_boundaries=True, confirm_text=True
    )
    rendered = client.post(f"/api/sessions/{session_id}/render", json=payload)
    assert rendered.status_code == 201, rendered.text


def test_upload_validation_original_integrity_and_manual_ocr_fallback(
    client, monkeypatch
):
    monkeypatch.setattr("book_page_studio.app.shutil.which", lambda _: None)
    session_id = create_session(client)
    buffer = BytesIO()
    Image.new("RGB", (32, 24), "white").save(buffer, format="PNG")
    original = buffer.getvalue()

    uploaded = client.post(
        f"/api/sessions/{session_id}/uploads",
        files=[("files", ("reader.png", original, "image/png"))],
    )
    assert uploaded.status_code == 201, uploaded.text
    upload = uploaded.json()["uploads"][0]
    assert upload["format"] == "PNG"
    assert uploaded.json()["ocr_available"] is False

    content = client.get(upload["content_url"])
    assert content.status_code == 200
    assert content.content == original
    ocr = client.post(upload["ocr_url"])
    assert ocr.status_code == 503
    assert "manually" in ocr.json()["detail"]

    invalid = client.post(
        f"/api/sessions/{session_id}/uploads",
        files=[("files", ("not-image.txt", b"not an image", "text/plain"))],
    )
    assert invalid.status_code == 415


def test_frontend_and_config_are_served(client):
    index = client.get("/")
    assert index.status_code == 200
    assert "Book Page Studio" in index.text
    config = client.get("/api/config").json()
    assert config["page_width"] == 1654
    assert config["page_height"] == 2339
    assert config["body_font_size"] == 52
    assert config["line_spacing"] == 76
