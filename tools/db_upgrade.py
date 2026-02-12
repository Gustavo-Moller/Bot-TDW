"""Aplica migracoes Alembic para o schema mais recente."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    root_dir = Path(__file__).resolve().parents[1]
    alembic_ini = root_dir / "alembic.ini"
    database_url = str(os.getenv("DATABASE_URL", "")).strip()
    if not database_url:
        print("DATABASE_URL nao definido. Configure a variavel e tente novamente.")
        return 1
    if not alembic_ini.exists():
        print(f"Arquivo nao encontrado: {alembic_ini}")
        return 1

    cmd = [
        sys.executable,
        "-m",
        "alembic",
        "-c",
        str(alembic_ini),
        "upgrade",
        "head",
    ]
    proc = subprocess.run(cmd, cwd=str(root_dir))
    return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
