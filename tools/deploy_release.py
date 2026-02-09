"""
Comando unico para preparar ambiente de producao e executar release.

Exemplo:
  python tools/deploy_release.py --public-url https://painel.seudominio.com
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def _run(cmd: list[str], cwd: Path) -> int:
    print(f"[run] {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=str(cwd))
    return int(proc.returncode)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--public-url", required=True, help="URL publica HTTPS do painel")
    parser.add_argument("--env-file", default=".env", help="Caminho do arquivo .env")
    parser.add_argument(
        "--skip-release",
        action="store_true",
        help="Apenas ajusta .env para producao, sem rodar deploy",
    )
    parser.add_argument(
        "--release-args",
        nargs="*",
        default=["--clean", "--root"],
        help="Argumentos extras para tools/vertra_release.py",
    )
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    switch_cmd = [
        sys.executable,
        "tools/switch_env_mode.py",
        "--mode",
        "production",
        "--public-url",
        args.public_url,
        "--env-file",
        args.env_file,
    ]
    rc = _run(switch_cmd, root)
    if rc != 0:
        return rc

    if args.skip_release:
        print("Ambiente de producao configurado; release nao executado (--skip-release).")
        return 0

    release_cmd = [sys.executable, "tools/vertra_release.py", *args.release_args]
    return _run(release_cmd, root)


if __name__ == "__main__":
    raise SystemExit(main())

