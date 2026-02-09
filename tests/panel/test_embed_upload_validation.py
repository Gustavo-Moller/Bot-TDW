from panel.routes.guild import _is_supported_image_bytes


def test_supported_image_bytes_accepts_png_jpeg_gif_webp():
    assert _is_supported_image_bytes(b"\x89PNG\r\n\x1a\nxxxx")
    assert _is_supported_image_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF")
    assert _is_supported_image_bytes(b"GIF89axxxxxx")
    assert _is_supported_image_bytes(b"RIFFxxxxWEBPzzzz")


def test_supported_image_bytes_rejects_unknown_payload():
    assert _is_supported_image_bytes(b"not-an-image") is False

