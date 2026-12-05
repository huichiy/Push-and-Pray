import json
from base64 import b64decode

import httpx
import pytest
from fastapi.testclient import TestClient

from app import rfq_upload
from app.main import app, get_core_model

CONTACT = {"customer_name": "Example Fabrication", "customer_email": "orders@example.com"}
PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a75kAAAAASUVORK5CYII=")
PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n%%EOF\n"
FULL_LINE = {
    "description": "mounting bracket",
    "description_confidence": 0.9,
    "extracted": {
        "material": {"value": "SS304", "confidence": 0.95},
        "thickness_mm": {"value": 2.0, "confidence": 0.92},
        "quantity": {"value": 100, "confidence": 0.9},
        "requested_delivery_date": {"value": "2030-12-19", "confidence": 0.94},
    },
}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CONVERSATION_DB_PATH", str(tmp_path / "rfqs.sqlite3"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with TestClient(app) as client:
        yield client


def stub_provider(monkeypatch, handler):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.sales_agent.httpx.AsyncClient",
        lambda **kwargs: async_client(transport=httpx.MockTransport(handler), **kwargs),
    )


def provider_extraction(line):
    return httpx.Response(200, json={
        "status": "completed",
        "output": [{"type": "message", "content": [{
            "type": "output_text", "text": json.dumps({"line_items": [line]}),
        }]}],
    })


def upload(client, filename, data, media_type, note=None, contact=CONTACT):
    fields = contact if note is None else {**contact, "message": note}
    return client.post(
        "/conversation/attachment", data=fields, files={"attachment": (filename, data, media_type)},
    )


@pytest.mark.parametrize(("filename", "data", "media_type", "input_type", "data_key"), [
    ("bracket.png", PNG, "image/png", "input_image", "image_url"),
    ("bracket.pdf", PDF, "application/pdf", "input_file", "file_data"),
])
def test_file_only_rfq_uses_the_same_extraction_contract(
    client, monkeypatch, scripted_model, filename, data, media_type, input_type, data_key,
):
    def provider(request):
        payload = json.loads(request.content)
        assert payload["store"] is False
        assert payload["text"]["format"]["name"] == "rfq_extraction"
        assert len(payload["input"][0]["content"]) == 1
        block = payload["input"][0]["content"][0]
        assert block["type"] == input_type
        assert block["detail"] == "high"
        prefix, encoded = block[data_key].split(",", 1)
        assert prefix == f"data:{media_type};base64"
        assert b64decode(encoded) == data
        assert CONTACT["customer_email"] not in request.content.decode()
        return provider_extraction(FULL_LINE)

    stub_provider(monkeypatch, provider)
    model = scripted_model(calls=(
        ("sales_agent", None), ("sales_agent", "Verify the part against the drawing."), ("cost_agent", None),
    ))
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: model)
    result = upload(client, filename, data, media_type)
    model.assert_complete()
    assert result.status_code == 200
    assert result.json()["status"] == "quoted"
    assert result.json()["extraction"] == {"line_items": [FULL_LINE]}


def test_unreadable_drawing_field_triggers_the_existing_live_clarification(client, monkeypatch, scripted_model):
    def provider(request):
        payload = json.loads(request.content)
        if isinstance(payload["input"], str):
            assert "2.5 mm" in payload["input"]
            return provider_extraction({
                **FULL_LINE, "extracted": {**FULL_LINE["extracted"], "thickness_mm": {"value": 2.5, "confidence": 0.97}},
            })
        assert payload["input"][0]["content"][1] == {"type": "input_text", "text": "Please use the attached drawing"}
        assert "blur" in payload["instructions"]
        return provider_extraction({
            **FULL_LINE, "extracted": {**FULL_LINE["extracted"], "thickness_mm": {"value": None, "confidence": 0}},
        })

    stub_provider(monkeypatch, provider)
    model = scripted_model()
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: model)
    response = upload(client, "drawing.png", PNG, "image/png", "Please use the attached drawing")
    assert response.status_code == 200
    reply = response.json()
    assert reply["status"] == "clarification"
    assert reply["message"] == "Could you confirm the following for this RFQ? thickness in mm."
    assert reply["extraction"]["line_items"][0]["extracted"]["thickness_mm"] == {"value": None, "confidence": 0}

    token = reply["status_url"].split("#rfq=", 1)[1]
    resolved = client.post(f"/conversation/{token}/clarify", json={"message": "2.5 mm"})
    model.assert_complete()
    assert resolved.json()["status"] == "quoted"
    assert resolved.json()["extraction"]["line_items"][0]["extracted"]["thickness_mm"]["value"] == 2.5


@pytest.mark.parametrize(("data", "status"), [(b"", 422), (b"not an image", 415)])
def test_empty_or_disguised_file_is_rejected(client, data, status):
    response = upload(client, "drawing.png", data, "image/png")
    assert response.status_code == status


def test_upload_size_is_enforced_even_for_multipart_body_without_content_length(client, monkeypatch):
    monkeypatch.setattr(rfq_upload, "MAX_REQUEST_BYTES", 350)
    request = client.build_request(
        "POST", "/conversation/attachment", data=CONTACT, files={"attachment": ("drawing.png", PNG, "image/png")},
    )
    request.headers.pop("content-length", None)
    assert client.send(request).status_code == 413


def test_valid_attachment_has_clear_error_without_model_credentials(client):
    response = upload(client, "drawing.pdf", PDF, "application/pdf")
    assert response.status_code == 503
    assert "type your RFQ" in response.json()["detail"]


def test_all_outage_requests_reupload_without_sending_attachment(client, monkeypatch):
    monkeypatch.setenv("SIMULATE_MODEL_429", "all")
    stub_provider(monkeypatch, lambda request: pytest.fail("Unexpected attachment provider call"))
    response = upload(client, "drawing.pdf", PDF, "application/pdf")
    assert response.status_code == 503
    assert "Try another file or type your RFQ" in response.json()["detail"]


def test_malformed_multipart_request_returns_a_customer_safe_error(client):
    response = client.post(
        "/conversation/attachment", content=b"not a multipart body",
        headers={"Content-Type": "multipart/form-data; boundary=upload"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Send one drawing photo or PDF with your RFQ."
