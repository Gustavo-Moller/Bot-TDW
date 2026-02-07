from app.events import messages
from types import SimpleNamespace


def test_normalize_allowed_domains_parses_and_deduplicates():
    values = messages._normalize_allowed_domains(
        "https://discord.com/\nwww.youtube.com,discord.com"
    )
    assert values == {"discord.com", "youtube.com"}


def test_is_url_allowed_supports_subdomain_match():
    allowed = {"discord.com", "youtube.com"}
    assert messages._is_url_allowed("https://discord.com/channels/1/2", allowed) is True
    assert messages._is_url_allowed("https://media.discord.com/abc.png", allowed) is True
    assert messages._is_url_allowed("https://evil.com/test", allowed) is False


def test_anti_link_ignores_attachment_urls():
    attachment = SimpleNamespace(
        url="https://cdn.discordapp.com/attachments/1/2/Z.png",
        proxy_url="https://media.discordapp.net/attachments/1/2/Z.png",
    )
    message = SimpleNamespace(attachments=[attachment], content="https://evil.com/test")

    urls = messages._build_urls(message)
    attachment_urls = messages._attachment_urls(message)
    allowed = set()

    blocked = [
        url for url in urls if url not in attachment_urls and not messages._is_url_allowed(url, allowed)
    ]

    assert blocked == ["https://evil.com/test"]
