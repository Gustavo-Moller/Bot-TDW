"""
Alterna configuracoes sensiveis do painel/webhook no arquivo .env.

Uso:
  python tools/switch_env_mode.py --mode local
  python tools/switch_env_mode.py --mode production --public-url https://painel.seudominio.com
"""

from __future__ import annotations

import argparse
from pathlib import Path


def _parse_env_lines(content: str) -> list[str]:
    return content.splitlines()


def _line_ending(content: str) -> str:
    if "\r\n" in content:
        return "\r\n"
    return "\n"


def _set_key(lines: list[str], key: str, value: str) -> None:
    prefix = f"{key}="
    for idx, raw in enumerate(lines):
        if raw.startswith(prefix):
            lines[idx] = f"{prefix}{value}"
            return
    lines.append(f"{prefix}{value}")


def _get_key(lines: list[str], key: str) -> str:
    prefix = f"{key}="
    for raw in lines:
        if raw.startswith(prefix):
            return raw[len(prefix) :].strip()
    return ""


def _load_env(path: Path) -> tuple[list[str], str]:
    if not path.exists():
        raise FileNotFoundError(f"Arquivo nao encontrado: {path}")
    content = path.read_text(encoding="utf-8-sig")
    return _parse_env_lines(content), _line_ending(content)


def _save_env(path: Path, lines: list[str], eol: str) -> None:
    path.write_text(eol.join(lines).rstrip() + eol, encoding="utf-8")


def _apply_local(lines: list[str]) -> None:
    host = _get_key(lines, "PANEL_HOST") or "127.0.0.1"
    port = _get_key(lines, "PANEL_PORT") or "8000"
    _set_key(lines, "PANEL_COOKIE_SECURE", "false")
    _set_key(lines, "PANEL_OPEN_ADMIN_BOOTSTRAP", "false")
    _set_key(lines, "MP_ALLOW_UNSIGNED_WEBHOOKS", "false")
    _set_key(lines, "PANEL_PUBLIC_URL", f"http://{host}:{port}")


def _apply_production(lines: list[str], public_url: str) -> None:
    if not public_url.lower().startswith("https://"):
        raise ValueError("Em production, --public-url deve comecar com https://")
    _set_key(lines, "PANEL_PUBLIC_URL", public_url.rstrip("/"))
    _set_key(lines, "PANEL_COOKIE_SECURE", "true")
    _set_key(lines, "PANEL_OPEN_ADMIN_BOOTSTRAP", "false")
    _set_key(lines, "MP_ALLOW_UNSIGNED_WEBHOOKS", "false")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("local", "production"), required=True)
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--public-url", default="")
    args = parser.parse_args()

    env_path = Path(args.env_file).resolve()
    lines, eol = _load_env(env_path)

    if args.mode == "local":
        _apply_local(lines)
    else:
        if not args.public_url.strip():
            raise ValueError("Informe --public-url para modo production.")
        _apply_production(lines, args.public_url.strip())

    _save_env(env_path, lines, eol)
    print(f"Modo aplicado: {args.mode}")
    print(f"Arquivo atualizado: {env_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

