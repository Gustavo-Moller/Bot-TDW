from pathlib import Path


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8", errors="replace")


def test_verification_labels_are_accented():
    routes = _read("panel/routes/guild.py")
    insta = _read("app/commands/insta_verification.py")

    assert 'title="Verificação"' in routes
    assert 'upsert_title="Verificação"' in routes
    assert "Canal de verificação não definido." in routes
    assert "Falha ao enviar verificação" in routes

    assert 'label="Solicitar verificação"' in insta
    assert 'title="Ticket de verificação"' in insta
    assert "Canal de tickets de verificação não configurado no painel." in insta


def test_no_mojibake_in_verification_files():
    targets = [
        "panel/routes/guild.py",
        "app/commands/insta_verification.py",
        "panel/templates/guild_parts/suporte.html",
    ]
    for target in targets:
        content = _read(target)
        assert "Ã" not in content, f"Mojibake encontrado em {target}"
        assert "Â" not in content, f"Mojibake encontrado em {target}"
