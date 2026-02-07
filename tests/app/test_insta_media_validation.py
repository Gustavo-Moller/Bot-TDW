import asyncio
from types import SimpleNamespace

from app.events import messages


class _Attachment:
    def __init__(self, filename: str, content_type: str | None, data: bytes):
        self.filename = filename
        self.content_type = content_type
        self._data = data

    async def read(self) -> bytes:
        return self._data


def test_collect_valid_insta_attachments_blocks_text_without_media():
    message = SimpleNamespace(attachments=[])
    files, reason = asyncio.run(messages._collect_valid_insta_attachments(message))
    assert files == []
    assert reason == "texto sem mídia"


def test_collect_valid_insta_attachments_blocks_invalid_attachment():
    message = SimpleNamespace(
        attachments=[_Attachment(filename="foto.png", content_type="image/png", data=b"")]
    )
    files, reason = asyncio.run(messages._collect_valid_insta_attachments(message))
    assert files == []
    assert reason == "anexo inválido"


def test_collect_valid_insta_attachments_blocks_unsupported_media():
    message = SimpleNamespace(
        attachments=[_Attachment(filename="arquivo.pdf", content_type="application/pdf", data=b"abc")]
    )
    files, reason = asyncio.run(messages._collect_valid_insta_attachments(message))
    assert files == []
    assert reason == "mídia não suportada"


def test_collect_valid_insta_attachments_accepts_supported_video():
    message = SimpleNamespace(
        attachments=[_Attachment(filename="clip.mp4", content_type="video/mp4", data=b"123")]
    )
    files, reason = asyncio.run(messages._collect_valid_insta_attachments(message))
    assert reason is None
    assert files == [("clip.mp4", b"123")]
