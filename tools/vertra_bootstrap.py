"""Bootstrap de inicializacao para Vertra.

Evita problemas de parsing de comandos no painel do provedor:
- localiza o requirements.txt automaticamente
- instala dependencias
- inicia o main.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _candidate_roots() -> list[Path]:
    here = Path(__file__).resolve()
    cwd = Path.cwd().resolve()
    roots = [
        cwd,
        here.parent.parent,  # repo root (tools/..)
        Path("/app"),
        Path("/app/Bot"),
    ]
    ordered: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = str(root)
        if key in seen:
            continue
        seen.add(key)
        ordered.append(root)
    return ordered


def _find_file(filename: str) -> Path | None:
    for root in _candidate_roots():
        path = root / filename
        if path.exists() and path.is_file():
            return path
    return None


def _run(command: list[str], *, cwd: Path | None = None) -> None:
    print("[vertra_bootstrap] run:", " ".join(command))
    subprocess.run(command, check=True, cwd=str(cwd) if cwd else None)


def main() -> int:
    req_path = _find_file("requirements.txt")
    main_path = _find_file("main.py")

    if req_path is None:
        print("[vertra_bootstrap] ERRO: requirements.txt nao encontrado")
        return 2
    if main_path is None:
        print("[vertra_bootstrap] ERRO: main.py nao encontrado")
        return 3

    project_root = main_path.parent
    print(f"[vertra_bootstrap] project_root={project_root}")
    print(f"[vertra_bootstrap] requirements={req_path}")

    try:
        _run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"], cwd=project_root)
        _run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-r", str(req_path)], cwd=project_root)
    except subprocess.CalledProcessError as exc:
        print(f"[vertra_bootstrap] falha no pip (exit={exc.returncode})")
        return int(exc.returncode or 1)

    # troca o processo atual para manter PID/monitoramento da plataforma
    os.chdir(project_root)
    os.execv(sys.executable, [sys.executable, str(main_path)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
