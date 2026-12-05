"""Read a bounded multipart RFQ upload and identify its format from the bytes."""

from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_ATTACHMENT_BYTES + 128 * 1024
SIZE_MESSAGE = "Choose a drawing photo or PDF no larger than 10 MB."
TYPE_MESSAGE = "Choose a JPEG, PNG, WebP, or PDF file."


@dataclass
class RFQUpload:
    filename: str
    data: bytes
    media_type: str
    fields: dict[str, str]


def _media_type(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


async def read_rfq_upload(request: Request) -> RFQUpload:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(415, "Send the drawing as a file upload.")

    size = 0

    async def bounded_body() -> AsyncIterator[bytes]:
        nonlocal size
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_REQUEST_BYTES:
                raise MultiPartException(SIZE_MESSAGE)
            yield chunk

    try:
        form = await MultiPartParser(
            request.headers, bounded_body(), max_files=1, max_fields=4, max_part_size=16 * 1024,
        ).parse()
    except MultiPartException as exc:
        if size > MAX_REQUEST_BYTES:
            raise HTTPException(413, SIZE_MESSAGE) from exc
        raise HTTPException(400, "Send one drawing photo or PDF with your RFQ.") from exc

    try:
        attachment = form.get("attachment")
        if not isinstance(attachment, UploadFile):
            raise HTTPException(422, "Choose a drawing photo or PDF to upload.")
        data = await attachment.read(MAX_ATTACHMENT_BYTES + 1)
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise HTTPException(413, SIZE_MESSAGE)
        if not data:
            raise HTTPException(422, "The attachment is empty. Choose another file.")
        media_type = _media_type(data)
        if not media_type:
            raise HTTPException(415, TYPE_MESSAGE)

        filename = (attachment.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        filename = "".join(character for character in filename if character.isprintable()).strip()[:160]
        fields = {name: value for name, value in form.items() if isinstance(value, str)}
        return RFQUpload(filename or "drawing", data, media_type, fields)
    finally:
        await form.close()
