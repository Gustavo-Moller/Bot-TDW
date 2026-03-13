from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def _run(cmd: list[str], cwd: Path) -> None:
    print("> " + " ".join(cmd))
    result = subprocess.run(cmd, cwd=cwd, check=False)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def _npm_command() -> str:
    return "npm.cmd" if sys.platform.startswith("win") else "npm"


def main() -> None:
    bot_root = Path(__file__).resolve().parents[1]
    workspace_root = bot_root.parent
    frontend_root = workspace_root / "painel-discord"
    frontend_dist = frontend_root / "dist"
    target_dir = bot_root / "panel" / "static" / "react_app"

    if not frontend_root.exists():
        raise SystemExit(f"Frontend nao encontrado: {frontend_root}")

    _run([_npm_command(), "run", "build"], frontend_root)

    if target_dir.exists():
        shutil.rmtree(target_dir)
    shutil.copytree(frontend_dist, target_dir)
    print(f"React panel synced to {target_dir}")


if __name__ == "__main__":
    main()
